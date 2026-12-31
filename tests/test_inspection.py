# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Universal inspection uses exact immutable evidence and existing owner IO."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import unicodedata
from time import perf_counter

import pytest
from _cli_support import _long_worker_script, _worker_body_started
from _control_support import Devlegate, control_fixture, git, invoke
from runtime_helpers import run_test_iteration
from service_harness import LiveService
from test_clean_preview import owner as preview_owner  # noqa: F401
from test_clean_preview import snapshot

from devlegate.abandonment_evidence import EvidenceError
from devlegate.inspection import (
    ExecutionObservation,
    TicketObservation,
    inspect_object,
)
from devlegate.ipc_client import request
from devlegate.ipc_protocol import IPCProtocolError, IPCRequest
from devlegate.ipc_server import dispatch_request
from devlegate.operational_log import execution_log_path
from devlegate.project_context import load_worker_project_context
from devlegate.prompt_journal import validate_component_manifest
from devlegate.runtime import DevlegateError
from devlegate.worker_egress import WorkerClaim, WorkerRunResult
from devlegate.worker_prompt import (
    WorkDirective,
    WorkerPromptInput,
    render_worker_prompt,
    worker_prompt_artifact_path,
    worker_prompt_sha256,
)


@pytest.fixture
def owner(request):
    return request.getfixturevalue("preview_owner")


def durable_snapshot(root):
    # mode=ro uses SQLite's transient WAL read marks in shared memory. Preserve
    # main database/WAL bytes and all other filesystem evidence in this assertion.
    return {path: value for path, value in snapshot(root).items()
            if not path.endswith(".sqlite3-shm")}


@pytest.mark.parametrize("kind", ["ticket", "execution", "workspace"])
def test_views_read_only(owner, kind):
    owner.status_view()  # Publish diagnostics before recording the read boundary.
    identifier = owner._state["execution_id"] if kind == "execution" else "T-1"
    state = owner._runtime_store.observe()
    before = durable_snapshot(owner.repo.parent)
    view = inspect_object(owner, kind, identifier)
    assert view == inspect_object(owner, kind, identifier)
    assert view["schema"] == (
        "devlegate.inspect-workspace.v3" if kind == "workspace"
        else f"devlegate.inspect-{kind}.v2"
    )
    assert view["informational"] and not view["mutation_authorized"]
    assert durable_snapshot(owner.repo.parent) == before
    assert owner._runtime_store.observe() == state
    if kind == "ticket":
        assert set(view["observation"]) == TicketObservation.__required_keys__
        assert view["observation"]["state"] == "review"
        assert view["observation"]["blob"]
    if kind == "execution":
        observation = view["observation"]
        assert set(observation) == ExecutionObservation.__required_keys__
        assert observation["id"] == identifier
        assert observation["provenance_state"] == "proved"
        assert observation["report"]["workspace_head"]


@pytest.mark.parametrize("kind", ["ticket", "execution", "workspace"])
@pytest.mark.parametrize("output", ["json", "yaml"])
def test_cli_read_only_ipc(tmp_path, monkeypatch, capsys, kind, output):
    from types import SimpleNamespace

    import devlegate.cli as cli
    from devlegate._vendor import nanoyaml

    monkeypatch.setattr(cli, "_project_target", lambda **_kw: SimpleNamespace(
        env_file=tmp_path / ".env",
    ))
    monkeypatch.setattr(cli.RuntimeLocator, "from_env", lambda _: SimpleNamespace(
        socket_path=tmp_path / "service.sock",
    ))
    def forbidden(*_args, **_kwargs):
        pytest.fail("machine output invoked human renderer")

    for name in ("_render_ticket_inspection", "_render_execution_inspection",
                 "_render_workspace_inspection", "render_grid"):
        monkeypatch.setattr(cli, name, forbidden)
    calls = []
    view = {"informational": True, "observation": {"id": "exact-id"}}
    monkeypatch.setattr(cli, "request", lambda *args, **kwargs: (
        calls.append((args[1:], kwargs)) or view
    ))
    arguments = ["devlegate", "inspect", kind, "exact-id"]
    monkeypatch.setattr(sys, "argv", [*arguments, f"--{output}"])
    assert cli.main() == 0
    assert calls == [(("inspect", {
        "object_type": kind, "object_id": "exact-id",
    }), {})]
    text = capsys.readouterr().out
    parsed = json.loads(text) if output == "json" else nanoyaml.loads(text)
    assert parsed == view


@pytest.mark.parametrize("payload", [
    {}, {"object_type": "ticket", "object_id": "../T-1"},
    {"object_type": "service", "object_id": None},
    {"object_type": "service", "object_id": "T-1"},
    {"object_type": "execution", "object_id": None},
    {"object_type": "prune", "object_id": "T-1"},
    {"object_type": "workspace", "object_id": "T-1", "apply": True},
    {"object_type": [], "object_id": "T-1"},
    {"object_type": "ticket", "object_id": "T-1", "include_prompt": True},
    {"object_type": "execution", "object_id": "exact", "include_prompt": 1},
])
def test_ipc_strict_validation(payload):
    with pytest.raises(IPCProtocolError, match="inspection"):
        dispatch_request(object(), IPCRequest(1, "invalid", "inspect", payload))


@pytest.fixture
def journal(owner):
    identifier = owner._state["execution_id"]
    return identifier, worker_prompt_artifact_path(owner.state_dir, identifier)


@pytest.mark.parametrize(("change", "status", "reason"), [
    ("missing", "missing", ""),
    ("legacy", "present", ""),
    ("digest", "unavailable", "SHA-256"),
    ("manifest", "unavailable", "manifest"),
    ("project-source", "unavailable", "component provenance"),
    ("execution", "unavailable", "mismatch"),
    ("ticket", "unavailable", "mismatch"),
    ("control", "unavailable", "admission"),
    ("project", "unavailable", "foreign"),
    ("file-link", "unavailable", "linked"),
    ("directory-link", "unavailable", "safely read"),
    ("fifo", "unavailable", "non-regular"),
    ("oversized", "unavailable", "IPC limit"),
    ("malformed", "unavailable", "Malformed"),
])
def test_prompt_journal_evidence_gaps(owner, journal, change, status, reason):
    from devlegate.ipc_protocol import MAX_PAYLOAD_BYTES

    identifier, path = journal
    payload = json.loads(path.read_text())
    path.unlink()
    if change == "missing":
        pass
    elif change == "file-link":
        alternate = path.with_suffix(".alternate")
        alternate.write_text(json.dumps(payload))
        path.symlink_to(alternate)
    elif change == "directory-link":
        alternate = path.parent.with_name("alternate")
        path.parent.rename(alternate)
        (alternate / path.name).write_text(json.dumps(payload))
        path.parent.symlink_to(alternate)
    elif change == "fifo":
        os.mkfifo(path)
    elif change == "oversized":
        with path.open("wb") as stream:
            stream.truncate(MAX_PAYLOAD_BYTES + 1)
    elif change == "malformed":
        path.write_bytes(b"\xff")
    else:
        if change == "legacy":
            del payload["components"], payload["project_key"]
        elif change == "manifest":
            payload["components"][0]["offset"] = 1
        elif change == "project-source":
            payload["components"][2]["source"]["documents"] = [{"path": "PRIVATE"}]
        else:
            fields = {"digest": "prompt_sha256", "execution": "execution_id",
                      "ticket": "ticket_id", "control": "admitted_control_head",
                      "project": "project_key"}
            payload[fields[change]] = "PRIVATE-FOREIGN-VALUE"
        path.write_text(json.dumps(payload))
        path.chmod(0o600)

    observation = inspect_object(
        owner, "execution", identifier, include_prompt=True,
    )["observation"]
    assert observation["provenance_state"] == "proved"
    assert observation["report"]["execution_id"] == identifier
    prompt = observation["worker_prompt"]
    assert prompt["status"] == status
    assert reason in prompt.get("reason", "")
    assert "PRIVATE" not in json.dumps(prompt)
    if change == "legacy":
        assert prompt["manifest"] == "absent"
        assert prompt["project_binding"] == "local generation"
        assert prompt["text_status"] == "unavailable"
        assert prompt["delivery"] == "constructed"
    assert "text" not in prompt


@pytest.mark.parametrize("kind", ["ticket", "workspace", "service"])
def test_cli_rejects_prompt_for_other_objects(monkeypatch, kind):
    from devlegate.cli import main

    args = ["T-1"] if kind != "service" else []
    monkeypatch.setattr(sys, "argv", ["devlegate", "inspect", kind, *args, "--prompt"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


@pytest.mark.parametrize("identifier", ["missing", "T-1", "HEAD", "main"])
def test_execution_never_falls_back(owner, identifier):
    before = snapshot(owner.repo.parent)
    with pytest.raises(EvidenceError, match="unique canonical committed report"):
        inspect_object(owner, "execution", identifier)
    assert snapshot(owner.repo.parent) == before


def test_execution_prefix_is_not_an_id(owner):
    identifier = owner._state["execution_id"]
    with pytest.raises(EvidenceError, match="unique canonical committed report"):
        inspect_object(owner, "execution", identifier[:-1])


@pytest.mark.parametrize(
    "change", ["duplicate", "foreign", "rewritten", "deleted-review",
               "rewritten-review"],
)
def test_execution_evidence_gaps(owner, change):
    control = owner.control_worktree
    identifier = owner._state["execution_id"]
    report = control / f"executions/T-1/{identifier}.json"
    if change == "duplicate":
        destination = control / f"executions/OTHER/{identifier}.json"
        destination.parent.mkdir()
        destination.write_bytes(report.read_bytes())
    elif change == "foreign":
        value = json.loads(report.read_text())
        value["ticket_id"] = "OTHER"
        report.write_text(json.dumps(value))
    elif change == "rewritten":
        value = json.loads(report.read_text())
        value["worker_claim"]["summary"] = "rewritten fixture"
        report.write_text(json.dumps(value))
    else:
        review = control / f"reviews/T-1/{identifier}.md"
        review.parent.mkdir(parents=True, exist_ok=True)
        review.write_text("exact historical feedback\n")
        git(control, "add", ".")
        git(control, "commit", "-m", "feedback fixture")
        if change == "deleted-review":
            review.unlink()
        else:
            review.write_text("rewritten current feedback\n")
    git(control, "add", ".")
    git(control, "commit", "-m", "evidence gap fixture")
    before = snapshot(owner.repo.parent)
    if change in {"duplicate", "foreign"}:
        with pytest.raises(EvidenceError):
            inspect_object(owner, "execution", identifier)
    else:
        view = inspect_object(owner, "execution", identifier)
        assert view["blockers"]
        if change == "rewritten":
            assert view["observation"]["provenance_state"] == "unproven"
        elif change == "deleted-review":
            assert view["observation"]["review"]["state"] == "deleted"
            assert "exact historical feedback" not in json.dumps(view)
            from devlegate.cli import _render_execution_inspection

            rendered = _render_execution_inspection(view)
            assert "Review state: deleted" in rendered
            assert "historical immutable review disappeared" in rendered
        else:
            assert view["observation"]["review"]["state"] == "unproven"
            assert json.dumps(view).count("rewritten current feedback") == 1
            assert "exact historical feedback" not in json.dumps(view)
    assert snapshot(owner.repo.parent) == before


def test_execution_without_worker_files_still_has_immutable_checkpoint(
    owner, monkeypatch,
):
    identifier = owner._state["execution_id"]
    from devlegate.resource_binding import ResourceBinding

    ResourceBinding.for_execution(
        owner.recovery_workspace_manager("T-1"), identifier,
    )
    monkeypatch.setattr(ResourceBinding, "for_generation",
                        lambda *_a, **_kw: pytest.fail("ordinary local intent read"))
    monkeypatch.setattr("devlegate.inspection.read_prompt_journal",
                        lambda *_a, **_kw: pytest.fail("ordinary prompt journal read"))
    before = snapshot(owner.repo.parent)
    view = inspect_object(owner, "execution", identifier)
    assert view["observation"]["provenance_state"] == "proved"
    assert not view["blockers"]
    assert "worker_prompt" not in view["observation"]
    from devlegate.cli import _render_execution_inspection

    text = _render_execution_inspection(view)
    assert "Publication provenance: proved" in text
    assert "Resource generation:" in text
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_committed_report_bytes_survive_checkout_filters(owner, monkeypatch, newline):
    import devlegate.log_reader as log_reader
    from devlegate.execution_result import (
        ExecutionReportError,
        ExecutionReportStore,
        build_execution_report,
    )

    control = owner.control_worktree
    # A checkout-only filter makes the mutable artifact disagree with
    # the blob, including for CR-only reports where Git's EOL filter does not act.
    script = (
        "import sys; "
        "sys.stdout.buffer.write(b'checkout-only\\n'+sys.stdin.buffer.read())"
    )
    git(control, "config", "filter.report-bytes.clean", "cat")
    git(control, "config", "filter.report-bytes.smudge",
        f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}")
    attributes = control / ".gitattributes"
    with attributes.open("a", encoding="utf-8") as stream:
        stream.write("\nexecutions/**/*.md -text filter=report-bytes\n")
    git(control, "add", ".gitattributes")
    git(control, "commit", "-m", "Disposable report checkout filter")
    content = f"# Findings{newline}café 日本語{newline}"
    report = build_execution_report(
        execution_id="byte-report", ticket_id="T-1", code_base_head="code",
        control_head=git(control, "rev-parse", "HEAD").stdout.strip(),
        execution_branch="branch", execution_path="path", workspace_head=None,
        run=WorkerRunResult(
            7, None, WorkerClaim("completed", "summary", (), (), content), None,
        ),
    )
    store = ExecutionReportStore(control)
    path = store.write(report)
    git(control, "add", "executions")
    git(control, "commit", "-m", "Publish exact report bytes")
    artifact = path.with_suffix(".md")
    artifact.unlink()
    git(control, "checkout-index", "--force", "--", report.report_artifact)
    assert artifact.read_bytes() == b"checkout-only\n" + content.encode("utf-8")
    with pytest.raises(ExecutionReportError, match="integrity mismatch"):
        store.read("T-1", report.execution_id)

    observation = log_reader._TicketControlObservation(
        control, "T-1", owner._workflow_paths(),
    )
    assert observation.observe()[1][-1] == report
    calls = []
    original = log_reader.observe_git

    def counted(*args, **kwargs):
        calls.append(args[1:])
        return original(*args, **kwargs)

    monkeypatch.setattr(log_reader, "observe_git", counted)
    assert observation.observe()[1][-1] == report
    assert calls == [("rev-parse", "--verify", "HEAD^{commit}")]
    view = inspect_object(owner, "execution", report.execution_id)
    assert not view["blockers"]
    assert view["observation"]["provenance_state"] == "proved"
    assert view["observation"]["artifact"]["state"] == "proved"
    assert view["observation"]["report"]["report_sha256"] == report.report_sha256
    assert view["observation"]["report"]["worker_claim"]["report"] == content

    # Corrupt only line-ending bytes in the committed evidence. A fresh reader
    # must reject it even when a text-mode observation would match the claim.
    artifact.write_bytes(content.replace(newline, "\n" if newline != "\n"
                                        else "\r\n").encode("utf-8"))
    git(control, "add", report.report_artifact)
    git(control, "commit", "-m", "Change report line-ending bytes")
    with pytest.raises(log_reader.LogReaderError, match="invalid execution chronology"):
        log_reader._TicketControlObservation(
            control, "T-1", owner._workflow_paths(),
        ).observe()
    # Exercise byte validation independently of the earlier history refusal.
    from devlegate.clean_preview import _tree

    with pytest.raises(log_reader.LogReaderError, match="integrity mismatch"):
        observation._read_report(
            path.relative_to(control).as_posix(), _tree(control, "HEAD", "executions"),
        )
    view = inspect_object(owner, "execution", report.execution_id)
    assert view["observation"]["artifact"]["state"] == "unproven"
    assert any("immutable artifact changed" in blocker for blocker in view["blockers"])
    assert any("digest mismatch" in blocker for blocker in view["blockers"])


@pytest.mark.parametrize("change", ["bytes", "identity", "malformed", "symlink"])
def test_committed_report_refuses_invalid_initial_publication(owner, change):
    from devlegate.execution_result import ExecutionReportStore, build_execution_report
    from devlegate.log_reader import LogReaderError, _TicketControlObservation

    control = owner.control_worktree
    report = build_execution_report(
        execution_id="invalid-report", ticket_id="T-1", code_base_head="code",
        control_head=git(control, "rev-parse", "HEAD").stdout.strip(),
        execution_branch="branch", execution_path="path", workspace_head=None,
        run=WorkerRunResult(
            7, None, WorkerClaim("completed", "summary", (), (), "café\n"), None,
        ),
    )
    path = ExecutionReportStore(control).write(report)
    if change == "bytes":
        path.with_suffix(".md").write_bytes("café\r\n".encode())
    elif change == "identity":
        payload = report.as_dict()
        payload["execution_id"] = "foreign"
        payload["report_artifact"] = "executions/T-1/foreign.md"
        path.write_text(json.dumps(payload))
    elif change == "malformed":
        path.write_text("{malformed")
    else:
        artifact = path.with_suffix(".md")
        artifact.unlink()
        artifact.symlink_to("foreign.md")
    git(control, "add", "executions")
    git(control, "commit", "-m", "Invalid initial report publication")
    with pytest.raises(LogReaderError):
        _TicketControlObservation(control, "T-1", owner._workflow_paths()).observe()
    if change == "bytes":
        view = inspect_object(owner, "execution", report.execution_id)
        assert view["observation"]["provenance_state"] == "unproven"
        assert view["observation"]["artifact"]["state"] == "unproven"
        assert any("digest mismatch" in blocker for blocker in view["blockers"])
        assert not any(
            "immutable artifact changed" in blocker for blocker in view["blockers"]
        )
    else:
        with pytest.raises((EvidenceError, json.JSONDecodeError)):
            inspect_object(owner, "execution", report.execution_id)


def test_workspace_does_not_read_private_authority(owner, monkeypatch):
    before = inspect_object(owner, "workspace", "T-1")
    monkeypatch.setattr(owner, "_state", object())
    after = inspect_object(owner, "workspace", "T-1")
    assert before == after


@pytest.mark.parametrize("columns", [80, 120])
def test_workspace_human_inventory_preserves_snapshot(owner, monkeypatch, columns):
    from devlegate.cli import _render_workspace_inspection

    monkeypatch.setenv("COLUMNS", str(columns))
    view = inspect_object(owner, "workspace", "T-1")
    before = json.dumps(view, sort_keys=True)
    text = _render_workspace_inspection(view)
    assert json.dumps(view, sort_keys=True) == before
    assert "does not authorize reset or prune" in text
    assert "Ticket ID: T-1" in text and "Dirty: no" in text
    assert view["observation"]["resources"]["path"] in text.replace("\n    ", "")
    assert all(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
                   for c in line) <= columns for line in text.splitlines())


def test_workspace_human_unknown_escapes_controls(owner, monkeypatch):
    from devlegate.cli import _render_workspace_inspection

    git(owner.repo, "worktree", "lock",
        str(owner.recovery_workspace_manager("T-1").path))
    view = inspect_object(owner, "workspace", "T-1")
    view["blockers"].append("界" * 200 + "\x1b")
    monkeypatch.setenv("COLUMNS", "80")
    text = _render_workspace_inspection(view)
    assert "Dirty: unknown" in text and "Locked: yes" in text
    assert "\\u001b" in text and "\x1b" not in text
    assert all(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
                   for c in line) <= 80 for line in text.splitlines())


@pytest.mark.parametrize("change", ["dirty", "locked", "disconnected"])
def test_workspace_human_real_blockers(owner, change):
    from pathlib import Path

    from devlegate.cli import _render_workspace_inspection
    from devlegate.resource_binding import ResourceBinding

    binding = ResourceBinding.for_execution(
        owner.recovery_workspace_manager("T-1"), owner._state["execution_id"],
    )
    if change == "dirty":
        (binding.manager.path / "implementation.txt").write_text("dirty\n")
    elif change == "locked":
        git(owner.repo, "worktree", "lock", str(binding.manager.path))
    else:
        remote = Path(git(owner.repo, "remote", "get-url", "origin").stdout.strip())
        remote.rename(remote.with_name("disconnected.git"))
    before = snapshot(owner.repo.parent)
    view = inspect_object(owner, "workspace", "T-1")
    text = _render_workspace_inspection(view)
    for blocker in view["blockers"]:
        safe = "".join(c if c.isprintable() else f"\\u{ord(c):04x}" for c in blocker)
        assert "".join(safe.split()) in "".join(text.split())
    assert ("Dirty: yes" if change == "dirty" else
            "Locked: yes" if change == "locked" else
             "Dirty: no") in text
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("owner", ["submodule"], indirect=True)
def test_workspace_human_submodule_observation(owner):
    from devlegate.cli import _render_workspace_inspection

    view = inspect_object(owner, "workspace", "T-1")
    text = _render_workspace_inspection(view)
    assert view["observation"]["resources"]["dirty"] is False
    assert "Dirty: no" in text


def test_workspace_cli_human_and_machine(owner, monkeypatch, capsys):
    import devlegate.cli as cli
    from devlegate._vendor import nanoyaml

    view = inspect_object(owner, "workspace", "T-1")
    monkeypatch.setattr(cli, "request", lambda *_a, **_kw: view)
    for output in (None, "--json", "--yaml"):
        monkeypatch.setattr(sys, "argv", ["devlegate", "inspect", "workspace", "T-1",
                                         *([output] if output else [])])
        assert cli.main() == 0
        text = capsys.readouterr().out
        if output == "--json":
            assert json.loads(text) == view
        elif output == "--yaml":
            assert nanoyaml.loads(text) == view
        else:
            assert "Local workspace observation" in text and "Dirty: no" in text


def test_active_worker_owner_snapshot_does_not_grant_authority(owner):
    owner._state.update(phase="agent_running")
    owner._publish_service_snapshot(worker_running=True)
    before = snapshot(owner.repo.parent)
    result = inspect_object(owner, "workspace", "T-1")
    assert result["observation"]["resources"]["dirty"] == "unknown"
    assert any("active worker" in blocker for blocker in result["blockers"])
    assert not result["mutation_authorized"]
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("kind", ["ticket", "execution", "workspace"])
def test_read_only_filesystem_and_no_sqlite_access(owner, monkeypatch, kind):
    owner.status_view()
    identifier = owner._state["execution_id"] if kind == "execution" else "T-1"
    permissions = {}
    for path in owner.repo.parent.rglob("*"):
        if not path.is_symlink():
            permissions[path] = path.stat().st_mode & 0o777
            path.chmod(permissions[path] & ~0o222)
    monkeypatch.setattr(owner._runtime_store, "observe",
                        lambda: pytest.fail("SQLite access"))
    before = snapshot(owner.repo.parent)
    try:
        assert inspect_object(owner, kind, identifier)["informational"]
        assert snapshot(owner.repo.parent) == before
    finally:
        for path, mode in permissions.items():
            path.chmod(mode)


def test_ticket_and_execution_do_not_require_remote(owner):
    from pathlib import Path

    remote = Path(git(owner.repo, "remote", "get-url", "origin").stdout.strip())
    remote.rename(remote.with_name("unavailable.git"))
    before = snapshot(owner.repo.parent)
    assert inspect_object(owner, "ticket", "T-1")["observation"]["id"] == "T-1"
    identifier = owner._state["execution_id"]
    view = inspect_object(owner, "execution", identifier)
    assert view["observation"]["id"] == identifier
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("kind", ["ticket", "workspace"])
def test_ambiguous_ticket_state_refused(owner, kind):
    control = owner.control_worktree
    source = control / owner.review_path / "T-1.md"
    (control / owner.todo_path / "T-1.md").write_bytes(source.read_bytes())
    git(control, "add", ".")
    git(control, "commit", "-m", "duplicate ticket fixture")
    before = snapshot(owner.repo.parent)
    with pytest.raises(EvidenceError, match="unique canonical committed state"):
        inspect_object(owner, kind, "T-1")
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("output", ["--yaml", None])
def test_cli_output_conventions(owner, monkeypatch, capsys, output):
    import devlegate.cli as cli

    monkeypatch.setattr(cli, "request", lambda *_a, **_kw: {
        "schema": "devlegate.inspect-ticket.v2", "informational": True,
    })
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "inspect", "ticket", "T-1", *([output] if output else []),
    ])
    assert cli.main() == 0
    assert "devlegate.inspect-ticket.v2" in capsys.readouterr().out


def test_unavailable_service_never_constructs_runtime(owner, monkeypatch, capsys):
    import devlegate.cli as cli
    from devlegate.ipc_client import IPCClientError

    def unavailable(*_args, **_kwargs):
        raise IPCClientError("service unavailable")

    monkeypatch.setattr(cli, "request", unavailable)
    monkeypatch.setattr(cli, "Devlegate", lambda *_a, **_kw: pytest.fail("new owner"))
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "inspect", "ticket", "T-1", "--json",
    ])
    assert cli.main() == 1
    assert "service unavailable" in capsys.readouterr().err


def test_status_unpublished_diagnostics(owner, short_state_dir, monkeypatch):
    from devlegate.ipc_client import IPCClientError
    from devlegate.ipc_server import UnixIPCServer

    monkeypatch.setattr("subprocess.Popen", lambda *_a, **_kw: pytest.fail("Git work"))
    server = UnixIPCServer(owner, short_state_dir / "status.sock")
    server.start()
    try:
        view = request(server.path, "status")
        with pytest.raises(IPCClientError, match="invalid request inspection"):
            request(server.path, "inspect", {
                "object_type": "service", "object_id": None,
            })
    finally:
        server.stop()
    assert view["diagnostics"]["state"] == "unavailable"
    assert view["service"]["instance_id"]
    assert view["execution"]["source"] == "owner_progress"
    assert view["workflow_observation"]["control_head"]


def test_status_does_not_enter_owner_queue(owner, monkeypatch):
    owner.status_view()
    monkeypatch.setattr(
        owner, "_submit_operator_command",
        lambda **_kwargs: pytest.fail("status entered owner queue"),
    )
    owner.begin_hosted_owner()
    from concurrent.futures import ThreadPoolExecutor

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            view = executor.submit(
                dispatch_request, owner, IPCRequest(1, "read", "status", {}),
            ).result(timeout=2)
    finally:
        owner.end_hosted_owner()
    assert view["diagnostics"]["state"] == "unavailable"
    assert view["workflow_observation"]["control_head"]
    assert view["service"]["instance_id"]


def _publish_newer_unbound_report(owner, *, amend=False):
    from dataclasses import replace

    from devlegate.execution_result import ExecutionReportStore

    control = owner.control_worktree
    store = ExecutionReportStore(control)
    first = store.list("T-1")[0]
    review = control / owner.review_path / "T-1.md"
    todo = control / owner.todo_path / "T-1.md"
    review.rename(todo)
    if amend:
        todo.write_text(todo.read_text().removesuffix("work\n")
                        + "PRIVATE DIFFERENT ASSIGNMENT\n")
    git(control, "add", ".")
    git(control, "commit", "-m", "retry admission fixture")
    second = replace(
        first, execution_id="newer-unbound", resource_generation=None,
        control_head=git(control, "rev-parse", "HEAD").stdout.strip(),
    )
    store.write(second)
    todo.rename(review)
    git(control, "add", ".")
    git(control, "commit", "-m", "publish unbound retry fixture")
    return first, second


def test_exact_report_does_not_traverse_other_attempts(owner, monkeypatch):
    first, second = _publish_newer_unbound_report(owner)
    from devlegate import inspection

    runner = inspection.bounded_git
    calls = []

    def exact(repo, *args, **kwargs):
        calls.append(args)
        assert "--first-parent" not in args
        if "log" in args:
            assert second.execution_id not in " ".join(args)
        return runner(repo, *args, **kwargs)

    monkeypatch.setattr(inspection, "bounded_git", exact)
    before = snapshot(owner.repo.parent)
    historical = inspect_object(owner, "execution", first.execution_id)["observation"]
    assert historical["report"] == first.as_dict()
    monkeypatch.setattr(inspection, "bounded_git", runner)
    latest = inspect_object(owner, "execution", second.execution_id)["observation"]
    assert latest["report"] == second.as_dict()
    assert historical["report"]["workspace_head"] == latest["report"]["workspace_head"]
    from devlegate.cli import _render_execution_inspection

    text = _render_execution_inspection({"observation": historical, "blockers": []})
    assert "not current local proof" in text
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("change", [
    "matching", "assignment", "other-product", "omitted-source", "legacy",
    "no-authorization",
])
def test_historical_prompt_checks_independent_admission(owner, journal, change):
    identifier, path = journal
    first, second = _publish_newer_unbound_report(owner, amend=True)
    assert first.execution_id == identifier
    owner._state["execution_id"] = second.execution_id
    owner._state.pop("worker_prompt_sha256", None)
    saved = json.loads(path.read_text())
    original = saved["prompt"]

    # Advance product independently. A valid new context is not the context of
    # the historical execution, even though both commits belong to this project.
    manifest = owner.repo / ".devlegate/project.md"
    manifest.write_text(manifest.read_text().removesuffix("---\n")
                        + '"worker":\n  - "README.md"\n---\n')
    (owner.repo / "README.md").write_text("PRIVATE NEW PRODUCT CONTEXT\n")
    git(owner.repo, "add", ".")
    git(owner.repo, "commit", "-m", "new product worker context")
    newer_base = git(owner.repo, "rev-parse", "HEAD").stdout.strip()

    if change in {"assignment", "other-product", "omitted-source"}:
        base = newer_base if change == "other-product" else first.code_base_head
        context = (None if change == "omitted-source"
                   else load_worker_project_context(owner.repo, base))
        rendered = render_worker_prompt(WorkerPromptInput(
            "PRIVATE DIFFERENT ASSIGNMENT\n" if change == "assignment" else "work\n",
            WorkDirective.FRESH, project=context,
        ))
        saved.update(
            prompt=rendered.text, prompt_sha256=worker_prompt_sha256(rendered.text),
            components=list(rendered.components),
        )
        assert validate_component_manifest(saved, rendered.text.encode()) is not None
        path.write_text(json.dumps(saved))
    elif change == "legacy":
        del saved["components"]
        path.write_text(json.dumps(saved))
    elif change == "no-authorization":
        database = owner._runtime_store.path
        database.rename(database.with_suffix(".preserved"))

    for include_prompt in (False, True):
        observation = inspect_object(
            owner, "execution", identifier, include_prompt=include_prompt,
        )["observation"]
        assert observation["report"] == first.as_dict()
        assert observation["provenance_state"] == "proved"
        if not include_prompt:
            assert "worker_prompt" not in observation
            continue
        prompt = observation["worker_prompt"]
        assert "PRIVATE" not in json.dumps(prompt)
        if change == "matching":
            assert prompt["status"] == "present" and prompt["manifest"] == "validated"
            assert prompt["project_component"] == "pinned"
            assert prompt["delivery"] == "constructed"
            # No worker route at admission.
            assert "project" not in prompt["components"]
            assert prompt.get("text") == (original if include_prompt else None)
        elif change == "legacy":
            assert prompt["status"] == "present" and prompt["manifest"] == "absent"
            assert "components" not in prompt and "text" not in prompt
            if include_prompt:
                assert prompt["text_status"] == "unavailable"
                assert "no component manifest" in prompt["text_reason"]
        else:
            assert prompt["status"] == "unavailable" and "text" not in prompt
            assert {
                "assignment": "admitted ticket",
                "other-product": "component provenance",
                "omitted-source": "component provenance",
                "no-authorization": "independent prompt admission",
            }[change] in prompt["reason"].lower()


@pytest.mark.parametrize("columns", [80, 120])
def test_execution_render_real_observation(owner, monkeypatch, columns):
    from devlegate.cli import _render_execution_inspection

    monkeypatch.setenv("COLUMNS", str(columns))
    view = inspect_object(owner, "execution", owner._state["execution_id"])
    obs = view["observation"]
    obs["report"]["worker_claim"]["summary"] = "first line\nsecond line"
    obs["review"] = {"state": "proved", "decision": "accepted",
                     "text": "review line one\nreview line two"}
    text = _render_execution_inspection(view)
    assert obs["id"] in text
    assert obs["report"]["workspace_head"] in text
    assert "Conclusion: completed" in text
    assert "first line\nsecond line" in text
    assert "Review state: proved" in text and "Decision: accepted" in text
    assert "review line one\nreview line two" in text
    # Long paths and identities stay intact even when they exceed the width.
    assert all(len(line) <= columns or any(len(word) > columns - 25
                                           for word in line.split())
               for line in text.splitlines())


def test_execution_cli_human_and_machine_views(owner, monkeypatch, capsys):
    import devlegate.cli as cli
    from devlegate._vendor import nanoyaml

    identifier = owner._state["execution_id"]
    view = inspect_object(owner, "execution", identifier)
    monkeypatch.setattr(cli, "request", lambda *_a, **_kw: view)
    monkeypatch.setattr(sys, "argv", ["devlegate", "inspect", "execution", identifier])
    assert cli.main() == 0
    text = capsys.readouterr().out
    assert "Execution inspection" in text and identifier in text
    assert "Publication provenance: proved" in text
    monkeypatch.setattr(cli, "_render_execution_inspection",
                        lambda *_a: pytest.fail("machine invoked human renderer"))
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "inspect", "execution", identifier, "--json",
    ])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out) == view
    monkeypatch.setattr(sys, "argv", [
        "devlegate", "inspect", "execution", identifier, "--yaml",
    ])
    assert cli.main() == 0
    assert nanoyaml.loads(capsys.readouterr().out) == view


def test_execution_render_proved_review(owner):
    from devlegate.cli import _render_execution_inspection

    identifier = owner._state["execution_id"]
    initial = inspect_object(owner, "execution", identifier)["observation"]
    control = owner.control_worktree
    path = control / f"reviews/T-1/{identifier}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"<!-- devlegate-review-v1\nticket: T-1\nexecution: {identifier}\n"
        f"checkpoint: {initial['report']['workspace_head']}\n"
        f"control: {initial['report']['control_head']}\n"
        "disposition: rework\n-->\nFirst finding\nSecond finding\n"
    )
    (control / owner.review_path / "T-1.md").rename(
        control / owner.todo_path / "T-1.md"
    )
    git(control, "add", ".")
    git(control, "commit", "-m", "review fixture")
    view = inspect_object(owner, "execution", identifier)
    assert view["observation"]["review"]["state"] == "proved"
    log = execution_log_path(owner.state_dir, owner._state_key, identifier)
    log.unlink(missing_ok=True)
    worker_prompt_artifact_path(owner.state_dir, identifier).unlink()
    absent = inspect_object(owner, "execution", identifier, include_prompt=True)
    assert absent["observation"]["review"] == view["observation"]["review"]
    assert absent["observation"]["worker_prompt"] == {"status": "missing"}
    log.mkdir(parents=True)
    unavailable = inspect_object(owner, "execution", identifier)["observation"]
    assert "local_log" not in unavailable
    assert unavailable["review"] == view["observation"]["review"]
    text = _render_execution_inspection(view)
    assert "Review state: proved" in text and "Decision: rework" in text
    assert "First finding\nSecond finding" in text


@pytest.mark.parametrize("output", ["--json", "--yaml", None, "oversized-response"])
def test_execution_prompt_cli_over_real_owner_socket(
    tmp_path, short_state_dir, monkeypatch, capsys, output,
):
    import devlegate.cli as cli
    from devlegate._vendor import nanoyaml
    from devlegate.ipc_client import request
    from devlegate.ipc_protocol import MAX_PAYLOAD_BYTES
    from devlegate.ipc_server import UnixIPCServer

    repo, config, _ = control_fixture(tmp_path)
    manifest = repo / ".devlegate/project.md"
    manifest.write_text(manifest.read_text().removesuffix("---\n")
                        + '"worker":\n  - "README.md"\n---\n')
    git(repo, "add", ".")
    git(repo, "commit", "-m", "worker context fixture")
    git(repo, "push", "origin", "main")
    project_commit = git(repo, "rev-parse", "HEAD").stdout.strip()
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    control = owner.control_worktree
    ticket = control / owner.todo_path / "T-1.md"
    assignment = (
        "ADMITTED ASSIGNMENT: café 界 🙂\r\nunsafe:\x1b[2J\x00\r\x85\u202e\n~~~\n"
    )
    if output == "oversized-response":
        # Leave room for prompt and journal metadata independently of template
        # wording; the review below makes the combined response exceed the cap.
        assignment += "x" * (MAX_PAYLOAD_BYTES * 7 // 8)
    ticket.write_bytes(
        ticket.read_bytes().removesuffix(b"work\n") + assignment.encode(),
    )
    git(control, "add", ".")
    git(control, "commit", "-m", "admit exact assignment fixture")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    delivered = []

    def worker(workspace, prompt, *, prompt_delivered_handler, **_kwargs):
        (workspace.path / "implementation.txt").write_text("implementation\n")
        delivered.append(prompt)
        prompt_delivered_handler()
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), (),
                                 "UNIQUE CANONICAL WORKER REPORT"), None,
        )

    monkeypatch.setattr(owner._workers, "run", worker)
    assert run_test_iteration(owner) == 0
    exact, = delivered
    setup_output = capsys.readouterr()
    assert "worker prompt sent:" in setup_output.out
    assert all("ADMITTED ASSIGNMENT" not in text
               for text in (setup_output.out, setup_output.err))
    identifier = owner._state["execution_id"]
    owner._state.pop("worker_prompt_sha256", None)
    if output == "oversized-response":
        # The journal remains readable, but the whole response will not fit.
        path = worker_prompt_artifact_path(owner.state_dir, identifier)
        assert path.stat().st_size <= MAX_PAYLOAD_BYTES
        review = control / f"reviews/T-1/{identifier}.md"
        review.parent.mkdir(parents=True, exist_ok=True)
        review.write_text("review fixture\n" + "x" * (MAX_PAYLOAD_BYTES // 8))
        git(control, "add", ".")
        git(control, "commit", "-m", "large committed review observation fixture")
        assert (inspect_object(owner, "execution", identifier, include_prompt=True)
                ["observation"]["worker_prompt"]["text"]) == exact
    log = execution_log_path(owner.state_dir, owner._state_key, identifier)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("PRIVATE LOG BODY\n")
    owner.status_view()
    socket = short_state_dir / "prompt-inspect.sock"
    server = UnixIPCServer(owner, socket)
    monkeypatch.setattr(cli, "request", lambda _, *args: request(socket, *args))
    owner.begin_hosted_owner()
    server.start()
    state = owner._runtime_store.observe()
    before = durable_snapshot(owner.repo.parent)

    def cli_request(flags, include_prompt):
        monkeypatch.setattr(sys, "argv", [
            "devlegate", "inspect", "execution", identifier, *flags,
        ])
        results = []
        thread = threading.Thread(target=lambda: results.append(cli.main()))
        thread.start()
        thread.join(5)
        assert results == [0]
        assert not owner._service_wake.is_set()
        captured = capsys.readouterr()
        assert not captured.err
        assert "PRIVATE LOG BODY" not in captured.out
        return captured.out

    try:
        default = cli_request(["--json"], False)
        observation = json.loads(default)["observation"]
        assert "worker_prompt" not in observation
        assert observation["id"] == identifier == observation["report"]["execution_id"]
        assert "ADMITTED ASSIGNMENT" not in default
        assert default.count("UNIQUE CANONICAL WORKER REPORT") == 1
        assert observation["artifact"]["state"] == "proved"
        fmt = "--json" if output == "oversized-response" else output
        explicit = cli_request(["--prompt", *([fmt] if fmt else [])], True)
        if fmt:
            parse = json.loads if fmt == "--json" else nanoyaml.loads
            parsed = parse(explicit)
            observed = parsed["observation"]["worker_prompt"]
            assert observed["sha256"] == worker_prompt_sha256(exact)
            assert project_commit not in json.dumps(observed.get("components"))
            assert observed["manifest"] == "validated"
            assert {"assignment", "project"} <= set(observed["components"])
            if output == "oversized-response":
                assert observed["text_status"] == "unavailable"
                assert "omit --prompt" in observed["text_reason"]
                assert "text" not in observed
                assert parsed["observation"]["report"] == observation["report"]
            else:
                assert observed["text"].encode() == exact.encode()
                assert observed["delivery"] == "sent"
        else:
            assert "ADMITTED ASSIGNMENT: café 界 🙂" in explicit
            assert "\\u001b[2J" in explicit
            assert not set(explicit).intersection("\x1b\x00\r\x85\u202e")
        assert durable_snapshot(owner.repo.parent) == before
        assert owner._runtime_store.observe() == state
        if output == "--json":
            artifact = control / observation["report"]["report_artifact"]
            artifact.write_text("REWRITTEN ARTIFACT MUST NOT REPLACE REPORT\n")
            git(control, "add", ".")
            git(control, "commit", "-m", "rewrite immutable artifact fixture")
            changed_before = durable_snapshot(owner.repo.parent)
            changed = request(socket, "inspect", {
                "object_type": "execution", "object_id": identifier,
            })
            assert changed["observation"]["report"] == observation["report"]
            assert changed["observation"]["artifact"]["state"] == "unproven"
            assert any("immutable artifact changed" in item
                       for item in changed["blockers"])
            assert "REWRITTEN ARTIFACT" not in json.dumps(changed)
            assert durable_snapshot(owner.repo.parent) == changed_before
    finally:
        server.stop()
        owner.end_hosted_owner()


@pytest.mark.parametrize("kind", ["ticket", "execution", "workspace"])
def test_real_socket_inspection_while_mutation_owner_is_held(
    owner, short_state_dir, kind,
):
    from devlegate.ipc_client import request
    from devlegate.ipc_server import UnixIPCServer

    owner.status_view()
    owner.begin_hosted_owner()
    identifier = owner._state["execution_id"] if kind == "execution" else "T-1"
    socket = short_state_dir / "inspect.sock"
    server = UnixIPCServer(owner, socket)
    server.start()
    before = snapshot(owner.repo.parent)
    try:
        with owner._operator_command_lock:
            result = request(socket, "inspect", {
                "object_type": kind, "object_id": identifier,
            })
        assert result["informational"]
        if kind == "workspace":
            assert result["observation"]["resources"]["dirty"] is False
        if kind == "execution":
            execution = result["observation"]
            assert execution["id"] == identifier
            assert execution["provenance_state"] == "proved"
            assert "worker_prompt" not in execution
        after = snapshot(owner.repo.parent)
        if kind == "ticket":
            # SQLite read transactions update WAL shared-memory reader locks.
            before = {path: value for path, value in before.items()
                      if not path.endswith(".sqlite3-shm")}
            after = {path: value for path, value in after.items()
                     if not path.endswith(".sqlite3-shm")}
        assert after == before
    finally:
        server.stop()
        owner.end_hosted_owner()


def test_current_ticket_ipc_without_git_or_owner_refresh(owner, short_state_dir,
                                                         monkeypatch):
    from devlegate import workflow_index
    from devlegate.ipc_server import UnixIPCServer

    head = git(owner.control_worktree, "rev-parse", "HEAD").stdout.strip()
    connection = owner._runtime_store._connect(read_only=False)
    workflow_index.initialize(connection)
    connection.execute("DELETE FROM workflow_observation")
    connection.commit()
    owner.begin_hosted_owner()
    server = UnixIPCServer(owner, short_state_dir / "current-ticket.sock")
    server.start()
    payload = {"object_type": "ticket", "object_id": "T-1"}
    try:
        def forbidden(*args, **kwargs):
            pytest.fail("ordinary ticket read attempted Git or owner refresh")

        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "Popen", forbidden)
            patch.setattr(owner, "_sync_control", forbidden)
            initial = request(server.path, "inspect", payload)["observation"]
            assert initial["resolution"] == "unknown"
            assert initial["freshness"] == "initializing"

        workflow_index.observe(connection, owner.control_worktree,
                               owner._workflow_paths(), head)
        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "Popen", forbidden)
            patch.setattr(owner, "_sync_control", forbidden)
            with owner._operator_command_lock:
                result = request(server.path, "inspect", payload)
            assert result["schema"] == "devlegate.inspect-ticket.v3"
            observation = result["observation"]
            assert observation["control_head"] == head
            assert observation["resolution"] == "resolved"
            assert observation["freshness"] == "current"
            workflow_index.mark_unknown(connection)
            failed = request(server.path, "inspect", payload)["observation"]
            assert failed["control_head"] == head
            assert failed["resolution"] == "resolved"
            assert failed["freshness"] == "unknown"
    finally:
        server.stop()
        owner.end_hosted_owner()
        connection.close()


def test_large_workflow_owner_and_bounded_ticket_ipc(
    owner, short_state_dir, monkeypatch,
):
    from devlegate import workflow_projection
    from devlegate.ipc_server import UnixIPCServer
    from devlegate.runtime import WorkflowBlockedError

    control = owner.control_worktree
    for number in range(220):
        (control / owner._workflow_paths()["todo"] / f"L-{number:03}.md").write_text(
            '---\n"type": "devlegate.ticket"\n'
            f'"title": "Large ordinary ticket {number}"\n---\n'
            + "Ordinary ticket body.\n" * 1060,
        )
    git(control, "add", "--all")
    git(control, "commit", "-m", "large valid workflow")
    head = git(control, "rev-parse", "HEAD").stdout.strip()
    runtime_before = owner._runtime_store.observe()

    socket = short_state_dir / "large.sock"
    server = UnixIPCServer(owner, socket)
    server.start()
    try:
        def durable_snapshot():
            return {
                k: v for k, v in snapshot(owner.repo.parent).items()
                if not k.endswith(".sqlite3-shm")
                and not (k.endswith(".sqlite3-wal") and not v[0])
            }

        calls, batches = [], []
        runner = workflow_projection.observe_git

        def counted(repo, *args, **kwargs):
            result = runner(repo, *args, **kwargs)
            calls.append(args)
            if args == ("cat-file", "--batch"):
                batches.append(len(result.stdout))
            return result

        with monkeypatch.context() as patch:
            patch.setattr(workflow_projection, "observe_git", counted)
            start = perf_counter()
            owner._observe_workflow_index(head)
            elapsed = (perf_counter() - start) * 1000
            cold_calls = len(calls)
            owner._observe_workflow_index(head)
            cold = owner._ticket_store(head=head, require_clean=True)
        assert len(batches) == 1 and batches[0] > 4 * 1024 * 1024
        assert len(cold.runnable) == 220
        assert cold.selected().id == "L-000"
        print(f"large workflow owner: {batches[0]} batch bytes, "
              f"{cold_calls} cold/{len(calls) - cold_calls} warm Git, "
              f"{elapsed:.2f} ms cold owner store")
        before = durable_snapshot()
        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "Popen",
                          lambda *_a, **_k: pytest.fail("Git in ordinary read"))
            patch.setattr(owner, "_submit_operator_command",
                          lambda *_a, **_k: pytest.fail("owner admission"))
            for _ in range(2):
                view = request(socket, "inspect", {
                    "object_type": "ticket", "object_id": "T-1",
                })
                assert view["observation"]["control_head"] == head
                assert len(json.dumps(view).encode()) < 2_000
        assert durable_snapshot() == before
        # Malformed unrelated evidence invalidates scheduling, not this object.
        (control / owner.todo_path / "BROKEN.md").write_text("not a ticket\n")
        requested = control / owner.review_path / "T-1.md"
        text = requested.read_text()
        requested.write_text(text.replace(
            "---\n", '---\n"depends_on": ["MISSING", "DUP"]\n', 1,
        ))
        for directory in (owner.todo_path, owner.backlog_path):
            (control / directory / "DUP.md").write_text(text)
        git(control, "add", ".")
        git(control, "commit", "-m", "unrelated malformed ticket")
        malformed_head = git(control, "rev-parse", "HEAD").stdout.strip()
        payload = {"object_type": "ticket", "object_id": "T-1"}
        assert request(socket, "inspect", payload)["observation"]["control_head"] == (
            head
        )
        owner._observe_workflow_index(malformed_head)
        before = durable_snapshot()
        view = request(socket, "inspect", payload)
        assert view["observation"]["state"] == "review"
        assert view["observation"]["control_head"] == malformed_head
        assert {item["id"]: item["resolution"]
                for item in view["observation"]["dependencies"]} == {
            "MISSING": "missing", "DUP": "ambiguous",
        }
        assert view["informational"] and not view["mutation_authorized"]
        assert durable_snapshot() == before
        assert owner._runtime_store.observe() == runtime_before
        with pytest.raises(WorkflowBlockedError):
            owner._ticket_store(head=malformed_head, require_clean=True)
    finally:
        server.stop()


@pytest.mark.parametrize("kind", ["ticket", "execution"])
def test_independent_ticket_missing_canonical_ref_fails_closed(
    owner, monkeypatch, kind,
):
    from devlegate.change_explorer import ObservationError

    # resolve_ref_commit uses check=False. A nonzero show-ref must never become
    # a fabricated successful CompletedProcess or cached/stale ticket evidence.
    identifier = "T-1" if kind == "ticket" else owner._state["execution_id"]
    inspect_object(owner, kind, identifier)
    monkeypatch.setattr(owner, "control_branch", "missing-control-ref")
    before = snapshot(owner.repo.parent)
    with pytest.raises(ObservationError, match="UNAVAILABLE"):
        inspect_object(owner, kind, identifier)
    assert snapshot(owner.repo.parent) == before


def test_expired_read_is_discarded_before_io(owner, monkeypatch):
    from devlegate.change_explorer import observation_budget

    owner.begin_hosted_owner()
    monkeypatch.setattr("devlegate.inspection.inspect_local_workspace",
                        lambda *_a, **_k: pytest.fail("expired read entered IO"))
    before = owner._runtime_store.observe()
    try:
        token = observation_budget.set((0, lambda: False))
        try:
            with pytest.raises(DevlegateError, match="observation unavailable"):
                owner.submit_inspect("workspace", "T-1", request_id="expired")
        finally:
            observation_budget.reset(token)
        assert not owner._operator_command_pending()
        assert owner._runtime_store.observe() == before
    finally:
        owner.end_hosted_owner()


def test_independent_ticket_revision_capture_reopen(
    owner, short_state_dir, monkeypatch,
):
    import devlegate.inspection as inspection
    from devlegate.ipc_client import IPCClientError
    from devlegate.ipc_server import UnixIPCServer

    owner.status_view()
    owner.begin_hosted_owner()
    server = UnixIPCServer(owner, short_state_dir / "revision.sock")
    server.start()
    entered, release = threading.Event(), threading.Event()
    describe = inspection._committed_ticket
    results = []
    old = git(owner.control_worktree, "rev-parse", "HEAD").stdout.strip()

    def held(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return describe(*args, **kwargs)

    monkeypatch.setattr(inspection, "_committed_ticket", held)
    monkeypatch.setattr(owner, "_submit_operator_command",
                        lambda *_a, **_k: pytest.fail("entered owner slot"))
    payload = {"object_type": "ticket", "object_id": "T-1", "exact": True}
    thread = threading.Thread(target=lambda: results.append(request(server.path,
                                                                   "inspect", payload)))
    try:
        thread.start()
        assert entered.wait(5)
        control = owner.control_worktree
        path = control / owner.review_path / "T-1.md"
        text = path.read_text()
        git(control, "mv", f"{owner.review_path}/T-1.md", f"{owner.todo_path}/T-1.md")
        new_path = control / owner.todo_path / "T-1.md"
        new_path.write_text(text.replace(
            "---\n", '---\n"depends_on": ["missing"]\n', 1,
        ))
        git(control, "add", ".")
        git(control, "commit", "-m", "Reopen same ID with different dependencies")
        new = git(control, "rev-parse", "HEAD").stdout.strip()
        release.set()
        thread.join(5)
        assert not thread.is_alive()
        original = results[0]["observation"]
        assert original["state"] == "review"
        assert original["depends_on"] == []
        assert original["provenance"]["control_head"] == old
        assert new not in original["provenance"]["history"]
        monkeypatch.setattr(inspection, "_committed_ticket", describe)
        current = request(server.path, "inspect", payload)
        assert current["observation"]["state"] == "todo"
        assert current["observation"]["depends_on"] == ["missing"]
        assert current["observation"]["dependencies"] == [
            {"id": "missing", "resolution": "missing", "entries": []},
        ]
        assert current["observation"]["provenance"]["control_head"] == new
        assert current["observation"]["provenance"]["history"][0] == new
        assert request(server.path, "inspect", payload) == current  # cache hit
        # A missing local execution workspace cannot invalidate committed tickets.
        workspace = owner.recovery_workspace_manager("T-1").path
        workspace.rename(workspace.with_name("detached-fixture"))
        assert request(server.path, "inspect", payload) == current
        new_path.write_text("malformed committed ticket\n")
        git(control, "add", ".")
        git(control, "commit", "-m", "Malformed current evidence")
        with pytest.raises(IPCClientError, match="invalid.*ticket"):
            request(server.path, "inspect", payload)
    finally:
        release.set()
        thread.join(5)
        server.stop()
        owner.end_hosted_owner()


@pytest.mark.parametrize(("kind", "include_prompt"), [
    ("ticket", False), ("execution", False), ("execution", True), ("workspace", False),
    ("inventory", False), ("preview", False),
])
def test_independent_ticket_admission_cancel_shutdown(
    owner, short_state_dir, monkeypatch, kind, include_prompt,
):
    import socket
    from types import SimpleNamespace

    import devlegate.change_explorer as explorer
    from devlegate.change_explorer import ObservationExpired, observation_timeout
    from devlegate.ipc_client import IPCClientError
    from devlegate.ipc_protocol import encode_request, send_frame
    from devlegate.ipc_server import UnixIPCServer

    owner.status_view()
    owner.begin_hosted_owner()
    server = UnixIPCServer(owner, short_state_dir / "cancel.sock")
    server.start()
    entered = [threading.Event(), threading.Event()]
    retired = [threading.Event(), threading.Event()]
    cancelled = [threading.Event(), threading.Event()]
    release = threading.Event()
    lock = threading.Lock()
    calls = []
    # Freeze only the observation clock, not the socket/server clock. Neither
    # disconnect nor shutdown may pass by waiting out the real 1.75s deadline.
    now = explorer.time.monotonic()
    monkeypatch.setattr(explorer, "time", SimpleNamespace(monotonic=lambda: now))

    def held(_owner, _identifier=None, *_args, **_kwargs):
        if kind not in {"inventory", "preview"}:
            assert getattr(_identifier, "execution_id", _identifier) == identifier
        deadline, is_cancelled = explorer.observation_budget.get()
        with lock:
            index = len(calls)
            calls.append(index)
        entered[index].set()
        try:
            while not release.wait(0.01):
                observation_timeout()
        except ObservationExpired:
            if deadline > now and is_cancelled():
                cancelled[index].set()
            raise
        finally:
            retired[index].set()

    endpoint = ("_observe_prompt" if include_prompt
                else "local_workspace_inventory" if kind in {"inventory", "preview"}
                else "inspect_local_workspace" if kind == "workspace"
                else f"inspect_committed_{kind}")
    if kind == "ticket":
        monkeypatch.setattr(type(owner), "_inspect_current_ticket", held)
    else:
        monkeypatch.setattr(f"devlegate.inspection.{endpoint}", held)
    identifier = owner._state["execution_id"] if kind == "execution" else "T-1"
    method = ("workspace-ls" if kind == "inventory" else "cleanup-workspaces"
              if kind == "preview" else "inspect")
    payload = ({} if kind == "inventory" else {"limit": 20} if kind == "preview"
               else {"object_type": kind, "object_id": identifier,
                     "include_prompt": include_prompt})
    clients = []
    try:
        for index in range(2):
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.connect(str(server.path))
            clients.append(client)
            stream = client.makefile("wb")
            send_frame(stream, encode_request(f"held-{index}", method, payload))
            stream.close()
            assert entered[index].wait(2)
        with pytest.raises(IPCClientError, match="capacity exhausted"):
            request(server.path, "inspect", {
                "object_type": "ticket", "object_id": "T-1",
            })
        assert request(server.path, "status")["service"]["instance_id"]
        clients[0].close()
        assert retired[0].wait(2)
        assert cancelled[0].is_set()
        assert not retired[1].is_set()
        # The disconnected request must free its slot while the other request
        # remains held; retirement alone precedes the runtime's slot release.
        assert owner._inspection_slots.acquire(timeout=2)
        owner._inspection_slots.release()
        server.stop()
        assert retired[1].wait(2)
        assert cancelled[1].is_set()
        assert owner._inspection_slots.acquire(blocking=False)
        assert owner._inspection_slots.acquire(blocking=False)
        owner._inspection_slots.release()
        owner._inspection_slots.release()
    finally:
        release.set()
        for client in clients:
            client.close()
        server.stop()
        owner.end_hosted_owner()


def test_independent_ticket_during_local_workspace_observation(
    owner, short_state_dir, monkeypatch,
):
    import devlegate.inspection as inspection
    from devlegate.ipc_client import IPCClientError
    from devlegate.ipc_server import UnixIPCServer

    owner.status_view()
    published_head = git(owner.control_worktree, "rev-parse", "HEAD").stdout.strip()
    server = UnixIPCServer(owner, short_state_dir / "owner-history.sock")
    server.start()
    entered, release = (threading.Event() for _ in range(2))
    observe = inspection._workspace_git
    errors = []

    def held(repo, *args, **kwargs):
        if "status" in args:
            entered.set()
            assert release.wait(5)
        return observe(repo, *args, **kwargs)

    monkeypatch.setattr(inspection, "_workspace_git", held)

    def workspace_client():
        try:
            request(server.path, "inspect", {
                "object_type": "workspace", "object_id": "T-1",
            })
        except IPCClientError as error:
            errors.append(error)

    client = threading.Thread(target=workspace_client)
    try:
        client.start()
        assert entered.wait(2)
        # A causal local observation gate beyond the former owner budget.
        assert not release.wait(0.8)
        ticket = request(server.path, "inspect", {
            "object_type": "ticket", "object_id": "T-1",
        })["observation"]
        assert ticket["state"] == "review"
        assert ticket["control_head"] == published_head
        assert ticket["freshness"] == "current"
        assert request(server.path, "status")["service"]["instance_id"]
        release.set()
        client.join(3)
        assert not client.is_alive()
        assert not errors
    finally:
        release.set()
        if client.ident is not None:
            client.join(5)
        server.stop()


def test_ticket_does_not_read_mutable_diagnostics(owner, monkeypatch):
    # Even malformed mutable diagnostics are neither read nor interpreted as
    # committed evidence or mutation permission by the independent route.
    monkeypatch.setattr(owner, "_state", object())
    result = owner.submit_inspect("ticket", "T-1", request_id="diagnostics")
    assert "live_diagnostics" not in result
    assert "reset" not in result["observation"]
    assert "rework_conflict" not in result["observation"]
    assert "transfer_conflict" not in result["observation"]
    assert result["informational"] and not result["mutation_authorized"]


def test_independent_execution_revision_reopen_and_retired_workspace(
    owner, short_state_dir, monkeypatch,
):
    import devlegate.inspection as inspection
    from devlegate.ipc_server import UnixIPCServer

    identifier = owner._state["execution_id"]
    initial = inspect_object(owner, "execution", identifier)["observation"]
    control = owner.control_worktree
    review_path = control / f"reviews/T-1/{identifier}.md"
    review_path.parent.mkdir(parents=True, exist_ok=True)
    review_path.write_text(
        f"<!-- devlegate-review-v1\nticket: T-1\nexecution: {identifier}\n"
        f"checkpoint: {initial['report']['workspace_head']}\n"
        f"control: {initial['report']['control_head']}\n"
        "disposition: accept\n-->\nAccepted prior cycle.\n"
    )
    git(control, "mv", f"{owner.review_path}/T-1.md", f"{owner.accepted_path}/T-1.md")
    git(control, "add", ".")
    git(control, "commit", "-m", "Accept exact prior execution")
    git(control, "mv", f"{owner.accepted_path}/T-1.md", f"{owner.done_path}/T-1.md")
    git(control, "commit", "-am", "Finish prior cycle")
    old = inspect_object(owner, "execution", identifier, include_prompt=True)
    assert old["observation"]["review"]["state"] == "proved"
    exact_prompt = old["observation"]["worker_prompt"]["text"]
    entered, release = threading.Event(), threading.Event()
    describe = inspection._execution

    def held(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return describe(*args, **kwargs)

    monkeypatch.setattr(inspection, "_execution", held)
    monkeypatch.setattr(owner, "_state", object())
    monkeypatch.setattr(owner, "_assert_repository_owner",
                        lambda: pytest.fail("entered mutation owner"))
    results = []
    server = UnixIPCServer(owner, short_state_dir / "execution-reopen.sock")
    server.start()
    payload = {"object_type": "execution", "object_id": identifier,
               "include_prompt": True}
    thread = threading.Thread(target=lambda: results.append(request(server.path,
                                                                   "inspect", payload)))
    try:
        thread.start()
        assert entered.wait(5)
        git(control, "mv", f"{owner.done_path}/T-1.md", f"{owner.todo_path}/T-1.md")
        ticket = control / owner.todo_path / "T-1.md"
        ticket.write_text(ticket.read_text() + "\nNew cycle specification.\n")
        git(control, "commit", "-am", "Reopen same ID with new specification")
        new_head = git(control, "rev-parse", "HEAD").stdout.strip()
        release.set()
        thread.join(5)
        assert not thread.is_alive()
        assert results == [old]
        monkeypatch.setattr(inspection, "_execution", describe)
        current = request(server.path, "inspect", payload)
        assert current["observation"]["control_head"] == new_head
        for field in ("report", "publication", "review", "artifact",
                      "worker_prompt"):
            assert current["observation"][field] == old["observation"][field]
        assert current["observation"]["worker_prompt"]["text"] == exact_prompt
        manager = owner.recovery_workspace_manager("T-1")
        manager.path.rename(manager.path.with_name("retired-fixture"))
        assert request(server.path, "inspect", payload) == current
        # Loss of required local admission proof refuses only the optional prompt.
        database = owner._runtime_store.path
        database.rename(database.with_suffix(".preserved"))
        unavailable = request(server.path, "inspect", payload)["observation"]
        assert unavailable["report"] == initial["report"]
        assert unavailable["review"] == current["observation"]["review"]
        assert unavailable["worker_prompt"]["status"] == "unavailable"
        assert "text" not in unavailable["worker_prompt"]
    finally:
        release.set()
        thread.join(5)
        server.stop()


@pytest.mark.parametrize("change", [
    "missing-report", "malformed-report", "malformed-review", "unavailable-git",
    "unauthorized", "missing-authorization",
])
def test_independent_execution_ipc_refusal(owner, short_state_dir, monkeypatch, change):
    from devlegate.ipc_client import IPCClientError
    from devlegate.ipc_server import UnixIPCServer

    identifier = owner._state["execution_id"]
    control = owner.control_worktree
    report_path = control / f"executions/T-1/{identifier}.json"
    if change == "missing-report":
        report_path.unlink()
    elif change == "malformed-report":
        report_path.write_text("malformed report\n")
    elif change == "malformed-review":
        review = control / f"reviews/T-1/{identifier}.md"
        review.parent.mkdir(parents=True, exist_ok=True)
        review.write_text("Feedback without exact attribution.\n")
    elif change == "missing-authorization":
        database = owner._runtime_store.path
        database.rename(database.with_suffix(".preserved"))
    if change in {"missing-report", "malformed-report", "malformed-review"}:
        git(control, "add", ".")
        git(control, "commit", "-m", "Unavailable exact evidence fixture")
    elif change == "unavailable-git":
        monkeypatch.setenv("PATH", str(short_state_dir))
    elif change == "unauthorized":
        monkeypatch.setattr("devlegate.ipc_server._peer_credentials_are_current_user",
                            lambda _connection: False)
        monkeypatch.setattr("devlegate.inspection.inspect_committed_execution",
                            lambda *_a, **_k: pytest.fail("unauthorized evidence read"))
        monkeypatch.setattr("devlegate.inspection.inspect_local_workspace",
                            lambda *_a, **_k: pytest.fail("unauthorized workspace"))
    state = owner._runtime_store.observe()
    server = UnixIPCServer(owner, short_state_dir / "refusal.sock")
    server.start()
    before = durable_snapshot(owner.repo.parent)
    try:
        payload = {"object_type": "execution", "object_id": identifier,
                   "include_prompt": True}
        if change == "malformed-review":
            value = request(server.path, "inspect", payload)
            assert value["observation"]["provenance_state"] == "proved"
            assert value["observation"]["review"]["state"] == "unproven"
            assert any("review unproven" in blocker for blocker in value["blockers"])
        elif change == "missing-authorization":
            value = request(server.path, "inspect", payload)
            observation = value["observation"]
            assert observation["provenance_state"] == "proved"
            assert observation["worker_prompt"]["status"] == "unavailable"
            assert "text" not in observation["worker_prompt"]
        else:
            with pytest.raises(IPCClientError) as error:
                request(server.path, "inspect", payload)
            assert "Assigned Work" not in str(error.value)
            if change == "unauthorized":
                with pytest.raises(IPCClientError):
                    request(server.path, "inspect", {
                        "object_type": "workspace", "object_id": "T-1",
                    })
        assert durable_snapshot(owner.repo.parent) == before
        assert owner._runtime_store.observe() == state
    finally:
        server.stop()


@pytest.mark.parametrize(("legacy_header", "failure"), [
    (False, None), (True, None),
    (False, "prior-report"), (False, "prior-publication"),
    (False, "prior-review"), (False, "generation-admission"),
])
def test_independent_execution_rework_prompt_exact_prior_review(
    owner, short_state_dir, monkeypatch, failure, legacy_header,
):
    from devlegate import inspection, worker_prompt
    from devlegate.change_explorer import ObservationError, observation_timeout
    from devlegate.ipc_server import UnixIPCServer

    previous = owner._state["execution_id"]
    first = inspect_object(
        owner, "execution", previous, include_prompt=True,
    )["observation"]
    control = owner.control_worktree
    path = control / f"reviews/T-1/{previous}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"<!-- devlegate-review-v1\nticket: T-1\nexecution: {previous}\n"
        f"checkpoint: {first['report']['workspace_head']}\n"
        f"control: {first['report']['control_head']}\n"
        "disposition: rework\n-->\nEXACT PRIOR REVIEW.\n"
    )
    git(control, "mv", f"{owner.review_path}/T-1.md", f"{owner.todo_path}/T-1.md")
    git(control, "add", ".")
    git(control, "commit", "-m", "Rework exact prior execution")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    if legacy_header:
        current_component = worker_prompt.review_prompt_component

        def historical_component(feedback, historical):
            title, body = current_component(feedback, historical)
            digest = worker_prompt.worker_prompt_sha256(feedback)
            source = f"reviews/T-1/{previous}.md (sha256:{digest})"
            lines = body.splitlines(keepends=True)
            return title, "".join([
                lines[0], f"Source: {source}\n\n", *lines[1:],
            ])

        monkeypatch.setattr(
            worker_prompt, "review_prompt_component", historical_component,
        )
    assert run_test_iteration(owner) == 0
    current = owner._state["execution_id"]
    assert current != previous
    current_report = inspect_object(owner, "execution", current)["observation"][
        "report"
    ]
    current_review = control / f"reviews/T-1/{current}.md"
    current_review.write_text(
        f"<!-- devlegate-review-v1\nticket: T-1\nexecution: {current}\n"
        f"checkpoint: {current_report['workspace_head']}\n"
        f"control: {current_report['control_head']}\n"
        "disposition: rework\n-->\nCURRENT EXACT REVIEW.\n"
    )
    git(control, "mv", f"{owner.review_path}/T-1.md", f"{owner.todo_path}/T-1.md")
    git(control, "add", ".")
    git(control, "commit", "-m", "Review current execution without another admission")
    calls = []
    prompt_offsets = []
    real_git = inspection.bounded_git
    real_observe_prompt = inspection._observe_prompt

    def record_git(repo, *args, **kwargs):
        calls.append(args)
        return real_git(repo, *args, **kwargs)

    def record_prompt(*args, **kwargs):
        prompt_offsets.append(len(calls))
        return real_observe_prompt(*args, **kwargs)

    monkeypatch.setattr(inspection, "bounded_git", record_git)
    monkeypatch.setattr(inspection, "_observe_prompt", record_prompt)
    monkeypatch.setattr(owner, "_state", object())
    server = UnixIPCServer(owner, short_state_dir / "rework-prompt.sock")
    server.start()
    try:
        old = request(server.path, "inspect", {
            "object_type": "execution", "object_id": previous, "include_prompt": True,
        })["observation"]
        calls.clear()
        prompt_offsets.clear()
        new = request(server.path, "inspect", {
            "object_type": "execution", "object_id": current, "include_prompt": True,
        })["observation"]
        assert old["review"]["state"] == "proved"
        assert old["worker_prompt"]["text"] == first["worker_prompt"]["text"]
        assert "EXACT PRIOR REVIEW" not in old["worker_prompt"]["text"]
        assert new["provenance_state"] == "proved"
        assert new["review"]["state"] == "proved"
        assert new["worker_prompt"]["review_binding"] == "verified"
        assert "EXACT PRIOR REVIEW" in new["worker_prompt"]["text"]
        assert (f"Source: reviews/T-1/{previous}.md" in new["worker_prompt"]["text"]
                ) is legacy_header
        assert (new["report"]["resource_generation"]
                == old["report"]["resource_generation"])
        assert new["report"]["execution_id"] != old["report"]["execution_id"]
        if failure is None:
            return

        admission = new["report"]["control_head"]
        target_path = {
            "prior-report": f"executions/T-1/{previous}.json",
            "prior-publication": f"executions/T-1/{previous}.json",
            "prior-review": f"reviews/T-1/{previous}.md",
            "generation-admission": f"{owner.todo_path}/T-1.md",
        }[failure]
        command = "log" if failure == "prior-publication" else "ls-tree"
        # Select the actual bounded-runner command from the successful proof.
        # The generation admission is the last matching tree read before prompt
        # validation; lifecycle reads of that same ticket must remain available.
        targets = [args for args in calls if command in args[:2]
                   and admission in args and args[-1] == target_path]
        assert targets
        target = targets[-1]
        occurrence = 1
        if failure == "generation-admission":
            target = ("ls-tree", "-r", "-z", admission, "--", target_path)
            occurrence = calls[:prompt_offsets[-1]].count(target)
            assert occurrence > 0
        state = owner._runtime_store.observe()
        before = durable_snapshot(owner.repo.parent)
        hits = 0
        refused = 0

        def unavailable_git(repo, *args, **kwargs):
            nonlocal hits, refused
            if args == target:
                hits += 1
                if hits >= occurrence:
                    # Run a real nonzero Git process through the bounded runner,
                    # without damaging evidence or exhausting the request budget.
                    assert observation_timeout() > 0
                    try:
                        return real_git(
                            repo, "show", "PRIVATE-OPTIONAL-PROOF-DIAGNOSTIC", **kwargs,
                        )
                    except ObservationError as error:
                        assert "UNAVAILABLE" in str(error)
                        refused += 1
                        raise
            return real_git(repo, *args, **kwargs)

        monkeypatch.setattr(inspection, "bounded_git", unavailable_git)
        for include_prompt in (False, True):
            hits = 0
            result = request(server.path, "inspect", {
                "object_type": "execution", "object_id": current,
                "include_prompt": include_prompt,
            })
            observed = result["observation"]
            for key in ("report", "blob", "publication", "provenance_state",
                        "control_head", "review", "artifact"):
                assert observed[key] == new[key]
            if not include_prompt:
                assert "worker_prompt" not in observed
                assert refused == 0
                continue
            assert observed["worker_prompt"]["status"] == "unavailable"
            assert "text" not in observed["worker_prompt"]
            assert "EXACT PRIOR REVIEW" not in json.dumps(observed["worker_prompt"])
            assert "PRIVATE-OPTIONAL-PROOF-DIAGNOSTIC" not in json.dumps(result)
        assert refused >= 1
        assert durable_snapshot(owner.repo.parent) == before
        assert owner._runtime_store.observe() == state
    finally:
        server.stop()


@pytest.mark.parametrize("retry", [False, True], ids=["scheduled", "retry"])
def test_live_worker_inspection(tmp_path, short_state_dir, monkeypatch, retry):
    from devlegate.execution_containment import DurableDeterministicContainmentProvider

    repo, config, _ = control_fixture(tmp_path)
    config.write_text(config.read_text() + f"\nSTATE_DIR={short_state_dir}\n")
    assert invoke(repo, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(repo)
    owner = Devlegate(config)
    service = LiveService(repo, config)
    # Native predecessor facts bind the actual launch root across owner reopen.
    owner._workers.containment_provider = DurableDeterministicContainmentProvider(
        service.registry_home / "containment",
    )
    control = owner.control_worktree
    original = (control / owner.todo_path / "T-1.md").read_text()

    def finish(workspace, _prompt, *, prompt_delivered_handler, **_kwargs):
        (workspace.path / "implementation.txt").write_text("historical change\n")
        prompt_delivered_handler()
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(owner._workers, "run", finish)
    assert run_test_iteration(owner) == 0
    historical = owner._state["execution_id"]
    evidence = inspect_object(owner, "execution", historical, include_prompt=True)[
        "observation"
    ]
    exact_prompt = evidence["worker_prompt"]["text"]
    report = evidence["report"]
    review = control / "reviews" / "T-1" / f"{historical}.md"
    review.parent.mkdir(parents=True)
    review.write_text(
        "<!-- devlegate-review-v1\nticket: T-1\n"
        f"execution: {historical}\ncheckpoint: {report['workspace_head']}\n"
        f"control: {report['control_head']}\ndisposition: rework\n-->\nDeferred.\n"
    )
    git(control, "mv", f"{owner.review_path}/T-1.md", f"{owner.backlog_path}/T-1.md")
    git(control, "add", ".")
    git(control, "commit", "-m", "Defer historical ticket with review")
    (control / owner.todo_path / "T-2.md").write_text(original)
    git(control, "add", ".")
    git(control, "commit", "-m", "Add current worker fixture")
    # Build distinct blobs and real path history without adding runnable work.
    for batch in range(5):
        for index in range(batch * 42, (batch + 1) * 42):
            ticket = f"S-{index:03}"
            dependency = f'"depends_on": ["S-{index - 1:03}"]\n' if index else ""
            (control / owner.backlog_path / f"{ticket}.md").write_text(
                f'---\n"title": "Scale fixture {ticket}"\n"type": "devlegate.ticket"\n'
                f"{dependency}"
                f"---\nHistorical workflow ticket {ticket}.\n",
            )
        git(control, "add", ".")
        git(control, "commit", "-m", f"Populate workflow batch {batch}")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    git(control, "gc", "--prune=now")
    if retry:
        monkeypatch.setattr(owner._workers, "run", lambda *_a, **_k: WorkerRunResult(
            1, None, None, None,
        ))
        assert run_test_iteration(owner) == 1
    control_head = git(control, "rev-parse", "HEAD").stdout.strip()

    worker, pid, attempts = (tmp_path / name for name in ("worker", "pid", "attempts"))
    _long_worker_script(worker)
    monkeypatch.setenv("DEVLEGATE_TEST_WORKER_PID", str(pid))
    monkeypatch.setenv("DEVLEGATE_TEST_ATTEMPTS", str(attempts))
    config.write_text(config.read_text().replace(
        "OPENCODE_BIN=true", f"OPENCODE_BIN={worker}",
    ))

    # A test-only Git delay makes a timeout and competing lifecycle request
    # deterministic. Only the workspace inspection's read-only command matches.
    real_git = shutil.which("git")
    gate, observed = tmp_path / "delay", tmp_path / "observing"
    release = tmp_path / "release-observation"
    ticket_gate = tmp_path / "ticket-delay"
    ticket_observed = tmp_path / "ticket-observing"
    trace = tmp_path / "owner-git.jsonl"
    wrapper = tmp_path / "git"
    wrapper.write_text(
        "#!/bin/sh\n"
        f"if [ -f {shlex.quote(str(ticket_gate))} ]; then\n"
        '  case " $* " in\n'
        '    *" log --format=%H --no-renames "*"/T-1.md"*)\n'
        f"      touch {shlex.quote(str(ticket_observed))}\n"
        f"      while [ -f {shlex.quote(str(ticket_gate))} ]; do sleep .01; done;;\n"
        '    *" log --format=%H --full-history "*'
        f'"executions/T-1/{historical}.json"*)\n'
        f"      touch {shlex.quote(str(ticket_observed))}\n"
        f"      while [ -f {shlex.quote(str(ticket_gate))} ]; do sleep .01; done;;\n"
        "  esac\nfi\n"
        f"if [ -f {shlex.quote(str(gate))} ]; then\n"
        '  case " $* " in\n'
        '    *" --literal-pathspecs "*" for-each-ref "*'
        '"refs/heads/devlegate/work/T-2"*)\n'
        f"      touch {shlex.quote(str(observed))}\n"
        f"      if [ -f {shlex.quote(str(release))} ]; then exec sleep 60; fi\n"
        f"      while [ -f {shlex.quote(str(gate))} ]; do sleep .01; done;;\n"
        "  esac\nfi\n"
        # The observation runners strip ambient GIT_* variables. Restore Trace2
        # only in this fixture and only for the service process tree.
        'if [ -n "$DEVLEGATE_TEST_OWNER_TRACE" ]; then\n'
        '  export GIT_TRACE2_EVENT="$DEVLEGATE_TEST_OWNER_TRACE"\n'
        "fi\n"
        f'exec {shlex.quote(real_git)} "$@"\n'
    )
    wrapper.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    with monkeypatch.context() as service_env:
        service_env.setenv("DEVLEGATE_TEST_OWNER_TRACE", str(trace))
        service.start()
    try:
        service.wait_ready()
        if retry:
            ack = service.cli("retry", "T-2")
            assert ack.returncode == 0, ack.stderr

        def worker_running():
            state, _ = owner._runtime_store.observe()
            return state.get("execution_stage") == "worker-running" and (
                _worker_body_started(pid, state["worker_identity"], attempts, 1)
            )

        service.wait_for(worker_running)
        before_state = owner._runtime_store.observe()
        state = before_state[0]
        active = state["execution_id"]

        def running_status_published():
            execution = request(service.locator.socket_path, "status")["execution"]
            return (execution["stage"], execution["execution_id"]) == (
                "worker-running", active,
            )

        # Persisting worker identity precedes the owner's status refresh, whose
        # Git porcelain calls can still take index.lock. Wait for the refreshed
        # view before installing the hook and taking the exact file snapshots.
        service.wait_for(running_status_published)
        # Native identity is visible before the scheduler acknowledgement commits.
        # Take the immutable observation baseline after that owner publication.
        before_state = owner._runtime_store.observe()
        worktree = owner.recovery_workspace_manager("T-2").path
        # The fixture, not inspection, changes the current worker's files.
        (worktree / "live.txt").write_text("worker changes\n")
        git(repo, "config", "filter.inspect-test.clean",
            f"touch {tmp_path / 'filter-ran'}")
        (worktree / ".gitattributes").write_text("* filter=inspect-test\n")
        hooks = repo / ".git" / "hooks"
        hook = hooks / "post-index-change"
        hook.write_text(f"#!/bin/sh\ntouch {tmp_path / 'hook-ran'}\n")
        hook.chmod(0o755)
        trees = [repo / ".git", control, owner.execution_worktree_root]
        before_files = [snapshot(path) for path in trees]

        def inspect(kind, identifier=None, *flags):
            args = [identifier] if identifier else []
            response = service.cli("inspect", kind, *args, *flags, "--json")
            assert response.returncode == 0, response.stderr
            view = json.loads(response.stdout)
            assert view["informational"] and not view["mutation_authorized"]
            version = 3 if (
                kind == "workspace" or (kind == "ticket" and "--exact" not in flags)
            ) else 2
            assert view["schema"] == f"devlegate.inspect-{kind}.v{version}"
            return view

        diagnostics = request(service.locator.socket_path, "status")
        assert diagnostics["execution"]["execution_id"] == active
        assert diagnostics["execution"]["stage"] == "worker-running"
        assert diagnostics["execution"]["source"] == "owner_progress"
        assert worker_running()
        refused = service.cli("inspect", "service", "--json")
        assert refused.returncode != 0 and "--request-id" in refused.stderr
        lookup = service.cli(
            "inspect", "service", "--request-id", "missing-live-request", "--json",
        )
        assert lookup.returncode == 0, lookup.stderr
        selected = json.loads(lookup.stdout)
        assert selected["receipt"]["certainty"] == "unknown"
        assert selected["instance_id"]
        assert selected["live_progress"]["state"] == "not_observed"
        assert not selected["mutation_authorized"] and not selected["samples_atomic"]
        current = inspect("ticket", "T-2")["observation"]
        assert (current["id"], current["state"]) == ("T-2", "todo")
        other = inspect("ticket", "T-1")["observation"]
        assert (other["id"], other["state"]) == ("T-1", "backlog")
        assert current["control_head"] == control_head
        assert other["control_head"] == control_head
        # Causal gate is in the actual ticket history subprocess. Hold it beyond
        # the former worker-owner budget while another ticket and service finish.
        ticket_gate.touch()
        slow = service.start_cli("inspect", "ticket", "T-1", "--exact", "--json")
        try:
            service.wait_for(ticket_observed.exists)
            start = perf_counter()
            # Use authenticated IPC here: CLI startup was already exercised above
            # and must not consume the gated query's short computation budget.
            assert request(service.locator.socket_path, "inspect", {
                "object_type": "ticket", "object_id": "T-2",
            })["observation"]["id"] == "T-2"
            assert request(service.locator.socket_path, "status")["execution"][
                "execution_id"
            ] == active
            print(f"independent queries during gated history: "
                  f"{(perf_counter() - start) * 1000:.2f} ms")
            assert worker_running()
            # Queries execute during the hold, rather than after a fixed hold
            # plus multiple CLI startups. The observed subprocess gate makes
            # the >750 ms independence proof causal, not a sleep-only race.
            with pytest.raises(subprocess.TimeoutExpired):
                slow.wait(timeout=max(0.85 - (perf_counter() - start), 0.001))
            ticket_gate.unlink()
            output, stderr = slow.communicate(timeout=5)
            assert slow.returncode == 0, stderr
            exact = json.loads(output)["observation"]
            assert exact["id"] == other["id"]
            assert exact["provenance"]["control_head"] == control_head
        finally:
            ticket_gate.unlink(missing_ok=True)
            if slow.poll() is None:
                slow.kill()
                slow.wait(timeout=5)
        execution = inspect("execution", historical)["observation"]
        assert execution["report"]["execution_id"] == historical
        assert execution["provenance_state"] == "proved"
        assert execution["review"]["state"] == "proved"
        assert "worker_prompt" not in execution
        assert inspect("execution", historical, "--prompt")["observation"][
            "worker_prompt"
        ]["text"] == exact_prompt
        ticket_observed.unlink()
        ticket_gate.touch()
        slow = service.start_cli(
            "inspect", "execution", historical, "--prompt", "--json",
        )
        try:
            service.wait_for(ticket_observed.exists)
            start = perf_counter()
            assert request(service.locator.socket_path, "inspect", {
                "object_type": "ticket", "object_id": "T-2",
            })["observation"]["id"] == "T-2"
            assert request(service.locator.socket_path, "status")["service"][
                "instance_id"
            ]
            assert worker_running()
            with pytest.raises(subprocess.TimeoutExpired):
                slow.wait(timeout=max(0.85 - (perf_counter() - start), 0.001))
            ticket_gate.unlink()
            output, stderr = slow.communicate(timeout=5)
            assert slow.returncode == 0, stderr
            captured = json.loads(output)["observation"]
            assert captured["report"] == execution["report"]
            assert captured["review"] == execution["review"]
            assert captured["worker_prompt"]["text"] == exact_prompt
            print(f"execution history held beyond owner budget: "
                  f"{(perf_counter() - start) * 1000:.2f} ms")
        finally:
            ticket_gate.unlink(missing_ok=True)
            if slow.poll() is None:
                slow.kill()
                slow.wait(timeout=5)
        workspace = inspect("workspace", "T-2")
        assert workspace["observation"]["ticket"]["id"] == "T-2"
        assert workspace["observation"]["resources"]["dirty"] == "unknown"
        assert any("active worker" in blocker for blocker in workspace["blockers"])

        # Repeat over real IPC without CLI startup time. The held worker does
        # not launch Git; no other owner work is requested during each sample.
        def measured(kind, identifier=None, *, prompt=False):
            payload = {"object_type": kind, "object_id": identifier}
            if prompt:
                payload["include_prompt"] = True
            with trace.open("rb") as events:
                events.seek(0, os.SEEK_END)
                start = perf_counter()
                view = (
                    request(service.locator.socket_path, "status") if kind == "status"
                    else request(service.locator.socket_path, "inspect", payload)
                )
                elapsed = (perf_counter() - start) * 1000
                rows = [json.loads(line) for line in events]
            commands = [row["argv"] for row in rows if row["event"] == "start"]
            assert not any(row["event"] == "child_start" for row in rows)
            blobs = sum("cat-file" in argv for argv in commands)
            logs = sum("log" in argv for argv in commands)
            mode = "retry" if retry else "scheduled"
            label = f"{kind} {identifier or ''}{' --prompt' if prompt else ''}".strip()
            print(f"{mode} {label}: {elapsed:.2f} ms IPC, {len(commands)} Git, "
                  f"{blobs} cat-file, {logs} log")
            if kind == "status":
                assert not commands
            else:
                assert view["informational"] and not view["mutation_authorized"]
            if kind == "ticket":
                assert not commands
            return view

        assert measured("status")["execution"]["execution_id"] == active
        ticket = measured("ticket", "S-209")["observation"]
        assert ticket["control_head"] == control_head
        assert ticket["depends_on"] == ["S-208"]
        assert len(ticket["dependencies"]) == 1
        assert ticket["dependencies"][0]["resolution"] == "resolved"
        assert measured("execution", historical)["observation"] == execution
        assert measured("execution", historical, prompt=True)["observation"][
            "worker_prompt"
        ]["text"] == exact_prompt
        current = measured("workspace", "T-2")["observation"]["resources"]
        assert current["dirty"] == "unknown"
        for args in (("workspace", "ls"), ("workspace", "prune", "--dry-run")):
            local = service.cli(*args, "--json")
            assert local.returncode == 0, local.stderr
            view = json.loads(local.stdout)
            assert view["dry_run"] and view["upstream"].startswith("unknown")
            assert any(row["ticket_id"] == "T-2" for row in view["decisions"])

        for args, message in (
            (("inspect", "execution", active), "no unique canonical committed report"),
            (("inspect", "ticket", "../T-2"), "canonical object ID"),
            (("inspect", "workspace", "missing-ticket"),
             "ticket has no unique canonical committed state"),
            (("workspace", "prune", "--apply"), "expired before claim"),
            (("retry", "T-2"), "expired before claim"),
        ):
            failed = service.cli(*args)
            assert failed.returncode != 0 and message in failed.stderr, failed.stderr
        assert worker_running()
        os.kill(state["worker_identity"]["pid"], 0)
        assert owner._runtime_store.observe() == before_state
        assert [snapshot(path) for path in trees] == before_files
        assert not (tmp_path / "filter-ran").exists()
        assert not (tmp_path / "hook-ran").exists()

        journal_path = worker_prompt_artifact_path(owner.state_dir, historical)
        saved = journal_path.with_suffix(".saved")
        journal_path.rename(saved)
        try:
            missing = inspect("execution", historical, "--prompt")["observation"]
            assert missing["report"] == report
            assert missing["worker_prompt"] == {"status": "missing"}
        finally:
            saved.rename(journal_path)

        if not retry:
            gate.touch()
            moving = service.start_cli("inspect", "workspace", "T-2", "--json")
            try:
                service.wait_for(observed.exists)
                (worktree / "live.txt").write_text("changed during inspection\n")
                gate.unlink()
                output, stderr = moving.communicate(timeout=5)
                assert moving.returncode == 0, stderr
                view = json.loads(output)
                assert view["observation"]["resources"]["dirty"] == "unknown"
                assert not view["mutation_authorized"]
            finally:
                gate.unlink(missing_ok=True)
                observed.unlink(missing_ok=True)
                if moving.poll() is None:
                    moving.kill()
                    moving.wait(timeout=5)

        release.touch()
        gate.touch()
        pending = service.start_cli(
            "inspect", "workspace", "T-2",
            "--json",
        )
        try:
            service.wait_for(observed.exists)
            assert pending.poll() is None
            status = request(service.locator.socket_path, "status")
            assert status["execution"]["execution_id"] == active
            if retry:
                # Stop during the workspace read without stealing retry's
                # owner slot or stage any replacement execution.
                start = perf_counter()
                stopped = service.cli("stop", "--force")
                assert stopped.returncode == 0, stopped.stderr
                print(f"stop during independent execution history: "
                      f"{(perf_counter() - start) * 1000:.2f} ms")
            _, stderr = pending.communicate(timeout=5)
            assert pending.returncode != 0 and "read-only observation" in stderr
            if retry:
                service.wait_exited()
                assert owner._runtime_store.observe()[0]["worker_identity"] is None
                with pytest.raises(ProcessLookupError):
                    os.kill(state["worker_identity"]["pid"], 0)
            else:
                assert "time budget expired" in stderr
                assert worker_running()
                assert owner._runtime_store.observe() == before_state
                assert inspect("ticket", "T-2")["observation"]["id"] == "T-2"
            assert attempts.read_text().splitlines() == ["attempt"]
            if not retry:
                observed.unlink()
                release.unlink()
                resetting = service.start_cli(
                    "inspect", "workspace", "T-2", "--json",
                )
                try:
                    service.wait_for(observed.exists)
                    assert resetting.poll() is None and gate.exists()
                    start = perf_counter()
                    ack = request(service.locator.socket_path, "reset", {
                        "ticket_id": "T-2",
                    }, mutable=True)
                    assert ack["status"] == "stopping-worker"
                    service.wait_for(lambda: request(
                        service.locator.socket_path, "status",
                    ).get("reset", {}).get("operation_id") == ack["operation_id"])
                    # The read was gated when RESET was requested. Its budget
                    # may expire while the owner publishes the admitted reset.
                    assert gate.exists()
                    print(f"reset during independent workspace observation: "
                          f"{(perf_counter() - start) * 1000:.2f} ms")
                    gate.unlink()
                    output, stderr = resetting.communicate(timeout=5)
                    if resetting.returncode == 0:
                        captured = json.loads(output)["observation"]
                        assert captured["ticket"]["control_head"] == control_head
                    else:
                        # Reset may consume the remaining query budget; the
                        # independent read must refuse honestly in that case.
                        assert "read-only observation" in stderr
                        assert "time budget expired" in stderr
                    service.wait_for(lambda: owner._runtime_store.observe()[0].get(
                        "worker_identity"
                    ) != state["worker_identity"])
                finally:
                    gate.unlink(missing_ok=True)
                    if resetting.poll() is None:
                        resetting.kill()
                        resetting.wait(timeout=5)
        finally:
            if pending.poll() is None:
                pending.kill()
                pending.wait(timeout=5)
    finally:
        gate.unlink(missing_ok=True)
        ticket_gate.unlink(missing_ok=True)
        if service.process.poll() is None:
            service.cli("stop", "--force")
        service.stop()


@pytest.mark.parametrize(
    "resolution", ["resolved", "missing", "ambiguous", "malformed"],
)
def test_direct_dependency_resolution_is_local(owner, monkeypatch, resolution):
    from devlegate import inspection

    control = owner.control_worktree
    requested = control / owner.review_path / "T-1.md"
    text = requested.read_text()
    requested.write_text(text.replace(
        "---\n", '---\n"depends_on": ["DEP"]\n', 1,
    ))
    dependency = control / owner.todo_path / "DEP.md"
    if resolution != "missing":
        dependency.write_bytes(
            b"\xff" if resolution == "malformed" else text.replace(
                "---\n", '---\n"depends_on": ["UNREAD-TRANSITIVE"]\n', 1,
            ).encode(),
        )
    if resolution == "ambiguous":
        (control / owner.review_path / "DEP.md").write_text(text)
    unrelated = control / owner.todo_path / "UNREAD-TRANSITIVE.md"
    unrelated.write_text("malformed unrelated/transitive body\n")
    git(control, "add", ".")
    git(control, "commit", "-m", "direct dependency evidence")
    head = git(control, "rev-parse", "HEAD").stdout.strip()
    forbidden = git(control, "rev-parse", f"{head}:{unrelated.relative_to(control)}")
    runner = inspection.bounded_git

    def local(repo, *args, **kwargs):
        assert forbidden.stdout.strip() not in args
        assert "--batch" not in args
        return runner(repo, *args, **kwargs)

    monkeypatch.setattr(inspection, "bounded_git", local)
    before = snapshot(owner.repo.parent)
    view = inspect_object(owner, "ticket", "T-1")
    [dep] = view["observation"]["dependencies"]
    assert dep["id"] == "DEP" and dep["resolution"] == resolution
    if resolution in {"resolved", "malformed"}:
        assert dep["entries"][0]["state"] == "todo"
    if resolution == "missing":
        from devlegate.cli import _render_ticket_inspection

        assert view["observation"]["depends_on"] == ["DEP"]
        assert "direct dependency DEP: missing" in view["blockers"]
        rendered = _render_ticket_inspection(view)
        assert "Ticket: DEP" in rendered
        assert "direct dependency DEP: missing" in rendered
    assert view["observation"]["provenance"]["control_head"] == head
    assert bool(view["blockers"]) == (resolution != "resolved")
    assert snapshot(owner.repo.parent) == before


@pytest.mark.parametrize("columns", [80, 120])
def test_ticket_render_evidence_and_long_text(monkeypatch, columns):
    from devlegate.cli import _render_ticket_inspection

    monkeypatch.setenv("COLUMNS", str(columns))
    body = "---\ntitle: café 界\n---\n\nLong ticket body\nsecond line\n"
    entry = {"state": "todo", "path": "tickets/todo/T-2.md", "blob": "a" * 40,
             "depends_on": ["missing"]}
    view = {"observation": {
        "id": "T-1", "title": "café 界", "type": "task", "state": "review",
        "path": "tickets/review/T-1.md", "blob": "b" * 40, "text": body,
        "depends_on": ["T-2"], "dependencies": [
            {"id": "T-2", "resolution": "ambiguous", "entries": [entry, entry]},
        ],
        "provenance": {"control_head": "c" * 40, "history": ["d" * 40]},
    }, "blockers": ["direct dependency T-2: ambiguous"]}
    text = _render_ticket_inspection(view)
    assert text.index("Captured committed ticket") < text.index("Direct dependencies")
    assert text.index("Blockers") < text.index("Control provenance")
    assert text.index("Ticket path history") < text.index("Ticket text")
    assert text.endswith(body)
    assert "café 界" in text and "\\u" not in text
    assert text.count("tickets/todo/T-2.md") == 2
    assert "direct dependency T-2: ambiguous" in text
    assert all(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
                   for c in line) <= columns for line in text.splitlines())


def test_ticket_render_unavailable_evidence():
    from devlegate.cli import _render_ticket_inspection

    text = _render_ticket_inspection({"observation": {}})
    assert "Blockers: unavailable" in text
    assert "History: unavailable" in text
    assert "Ticket text (captured committed blob)\nunavailable" in text


def test_ticket_render_escapes_terminal_controls():
    from devlegate.cli import _render_ticket_inspection

    text = _render_ticket_inspection({"observation": {
        "title": "café\x1b[2J", "text": "body\n\x1b[31mred\n",
    }})
    assert "café\\u001b[2J" in text
    assert "body\n\\u001b[31mred\n" in text
    assert "\x1b" not in text


@pytest.mark.parametrize(
    "change", ["missing-ticket", "missing-report", "symlink-report"],
)
def test_workspace_missing_working_evidence_remains_inspectable(owner, change):
    control = owner.control_worktree
    if change == "missing-ticket":
        path = control / owner.review_path / "T-1.md"
    else:
        path = control / f"executions/T-1/{owner._state['execution_id']}.json"
    path.unlink()
    if change == "symlink-report":
        path.symlink_to(owner.repo / ".git/config")
    before = snapshot(owner.repo.parent)
    view = inspect_object(owner, "workspace", "T-1")
    assert view["observation"]["ticket"]["id"] == "T-1"
    assert view["observation"]["resources"]["dirty"] is False
    assert snapshot(owner.repo.parent) == before
