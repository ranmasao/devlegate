# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
# ruff: noqa: F403, F405, I001
"""Cross-layer control probes; stronger service companions remain authoritative."""

from dataclasses import replace

from _control_support import *  # noqa: F403,F405
from devlegate.git import resolve_commit

def test_product_workflow_copy_fails_closed(tmp_path):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    (working / "kanban/todo").mkdir(parents=True)
    result = invoke(working, "status", "--json", config=config)
    assert result.returncode == 1
    assert "product checkout" in json.loads(result.stdout)["plan"]["reason"]

def test_unrelated_local_parent_blocks_lifecycle_reset(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    monkeypatch.setattr(
        devlegate._workers,
        "run",
        lambda _workspace, _prompt, **_kwargs: WorkerRunResult(1, None, None, None),
    )
    monkeypatch.setattr(
        devlegate,
        "_apply_execution_lifecycle",
        lambda _report: (_ for _ in ()).throw(
            DevlegateError("simulated lifecycle interruption")
        ),
    )
    with pytest.raises(DevlegateError, match="simulated lifecycle interruption"):
        run_test_iteration(devlegate)
    report = ExecutionReport.from_dict(devlegate._state["pending_execution_report"])
    control = next((state / "worktrees").glob("*/control"))
    (control / "manual.txt").write_text("unrelated\n")
    git(control, "add", "manual.txt")
    git(control, "commit", "-m", "unrelated local commit")
    manual = git(control, "rev-parse", "HEAD").stdout.strip()
    Devlegate._apply_lifecycle_once(devlegate, report)
    lifecycle = git(control, "rev-parse", "HEAD").stdout.strip()

    architect = tmp_path / "architect"
    git(tmp_path, "clone", tmp_path / "remote.git", architect)
    git(architect, "config", "user.email", "test@example.com")
    git(architect, "config", "user.name", "Test User")
    git(architect, "switch", "-c", "architect-control", "origin/devlegate/control")
    (architect / "kanban/todo/T-2.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Future"\n---\nfuture\n'
    )
    git(architect, "add", "-A")
    git(architect, "commit", "-m", "add future ticket")
    remote_descendant = git(architect, "rev-parse", "HEAD").stdout.strip()
    git(architect, "push", "origin", "HEAD:refs/heads/devlegate/control")

    recovered = Devlegate(config)
    with pytest.raises(
        DevlegateError, match="parent is not on the fresh remote lineage"
    ):
        run_test_iteration(recovered)
    assert git(control, "rev-parse", "HEAD").stdout.strip() == lifecycle
    assert manual in git(control, "log", "--format=%H").stdout.splitlines()
    remote_head = git(
        tmp_path / "remote.git", "rev-parse", "refs/heads/devlegate/control"
    ).stdout.strip()
    assert remote_head == remote_descendant
    assert recovered._state["phase"] == "agent_running"

def test_accepted_ticket_is_fast_forward_integrated_and_completed(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 0
    control = next((state / "worktrees").glob("*/control"))
    review = control / "kanban/review/T-1.md"
    review.write_text(
        review.read_text() + "\n<!-- devlegate: curator-note -->\nLooks good.\n"
    )
    git(control, "add", "-A")
    git(control, "commit", "-m", "append curator review note")
    review.rename(control / "kanban/accepted/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept implementation")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    assert run_test_iteration(devlegate) == 0

    assert (working / "implementation.txt").is_file()
    assert not (control / "kanban/accepted/T-1.md").exists()
    assert (control / "kanban/done/T-1.md").is_file()
    integration_message = git(control, "log", "-1", "--format=%B").stdout
    assert git(control, "log", "-1", "--pretty=%s").stdout.strip() == (
        "T-1: Control ticket (integrated)"
    )
    assert "Worker result:\nimplemented" in integration_message
    assert "Devlegate-Execution:" in integration_message
    assert "Devlegate integrate T-1" not in integration_message
    assert (
        git(working, "rev-parse", "HEAD").stdout.strip()
        == git(working, "rev-parse", "origin/main").stdout.strip()
    )
    execution_path = devlegate.execution_worktree_root / "work" / "T-1"
    assert not execution_path.exists()
    assert not any(
        item.get("branch") == "devlegate/work/T-1"
        for item in ExecutionWorkspaceManager(
            devlegate.repo, devlegate.execution_worktree_root, "T-1"
        )._registrations().values()
    )
    assert resolve_commit(devlegate.repo, "refs/heads/devlegate/work/T-1") is None
    assert git(
        working, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout == ""


def test_done_cleanup_recovery_after_process_loss_before_state_clear(
    tmp_path, monkeypatch
):
    """Replay clears the integration dependency before retiring its resources."""
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 0
    control = next((state / "worktrees").glob("*/control"))
    review = control / "kanban/review/T-1.md"
    review.write_text(review.read_text() + "\n<!-- devlegate: curator-note -->\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept review")
    review.rename(control / "kanban/accepted/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept implementation")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    original_save = engine._save_state

    def crash_before_clear(phase, **kwargs):
        if kwargs.get("accepted_integration") is None and kwargs.get(
            "handled_control_head"
        ):
            raise RuntimeError("simulated process loss after cleanup")
        return original_save(phase, **kwargs)

    monkeypatch.setattr(engine, "_save_state", crash_before_clear)
    with pytest.raises(RuntimeError, match="simulated process loss"):
        run_test_iteration(engine)

    assert engine._state.get("accepted_integration", {}).get("ticket_id") == "T-1"
    execution_path = engine.execution_worktree_root / "work" / "T-1"
    assert execution_path.is_dir()
    assert resolve_commit(engine.repo, "refs/heads/devlegate/work/T-1") is not None
    assert git(
        working, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout

    # Synchronization may advance applicability past DONE before its local
    # acknowledgement. Replay must keep the original obligation, rather than
    # trying to rewind the retained verified boundary to the integration.
    (control / "unrelated-after-done.txt").write_text("later canonical commit\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "advance control after done before acknowledgement")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    restarted = Devlegate(config)
    assert restarted._state.get("accepted_integration", {}).get("ticket_id") == "T-1"
    monkeypatch.setattr(
        ExecutionReportStore, "list",
        lambda *_a, **_k: pytest.fail("settled cleanup rediscovered report history"),
    )
    assert run_test_iteration(restarted) == 0
    assert restarted._state.get("accepted_integration") is None
    assert (working / "implementation.txt").is_file()
    assert (control / "kanban/done/T-1.md").is_file()
    assert not execution_path.exists()
    assert resolve_commit(engine.repo, "refs/heads/devlegate/work/T-1") is None
    assert (
        git(working, "ls-remote", "origin", "refs/heads/devlegate/work/T-1").stdout
        == ""
    )


def test_hosted_cleanup_recovers_after_published_done_before_retirement(
    tmp_path, monkeypatch
):
    """Startup discovery retires resources left after a post-done interruption."""
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    config.write_text(config.read_text() + "POLL_INTERVAL=0\n")
    monkeypatch.chdir(working)
    engine = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 0
    control = next((state / "worktrees").glob("*/control"))
    review = control / "kanban/review/T-1.md"
    review.write_text(review.read_text() + "\n<!-- devlegate: curator-note -->\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept review")
    review.rename(control / "kanban/accepted/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept implementation")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    def interrupt_before_retirement(*_args):
        raise RuntimeError("simulated process loss before workspace retirement")

    monkeypatch.setattr(
        engine, "_retire_integrated_workspace", interrupt_before_retirement
    )
    with pytest.raises(RuntimeError, match="simulated process loss"):
        run_test_iteration(engine)

    execution_path = engine.execution_worktree_root / "work" / "T-1"
    assert execution_path.is_dir()
    assert resolve_commit(engine.repo, "refs/heads/devlegate/work/T-1") is not None
    assert git(
        working, "ls-remote", "origin", "refs/heads/devlegate/work/T-1"
    ).stdout
    assert (control / "kanban/done/T-1.md").is_file()

    with LiveService(working, config) as service:
        service.wait_for(
            lambda: (
                not execution_path.exists()
                and resolve_commit(
                    working, "refs/heads/devlegate/work/T-1"
                )
                is None
                and not git(
                    working,
                    "ls-remote",
                    "origin",
                    "refs/heads/devlegate/work/T-1",
                ).stdout
            )
        )

    assert ExecutionReportStore(control).list("T-1")
    assert (working / "implementation.txt").is_file()


def test_unclassified_review_edit_after_admission_fails_closed(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 0
    control = next((state / "worktrees").glob("*/control"))
    review = control / "kanban/review/T-1.md"
    review.write_text(review.read_text() + "\nChanged acceptance criteria.\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "alter review criteria")
    review.rename(control / "kanban/accepted/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept altered implementation")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    with pytest.raises(
        DevlegateError,
        match="review content changed after admission|no live ACCEPT relation",
    ):
        run_test_iteration(devlegate)


def test_accepted_ticket_uses_newest_review_generation_at_same_checkpoint(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 0
    control = next((state / "worktrees").glob("*/control"))
    review = control / "kanban/review/T-1.md"
    first = ExecutionReportStore(control).list("T-1")[0]

    review.rename(control / "kanban/todo/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "retry review generation")
    retry_parent = git(control, "rev-parse", "HEAD").stdout.strip()

    from devlegate.resource_binding import ResourceBinding

    with devlegate._lock():
        prior = devlegate._execution_generation_binding()
        current = ResourceBinding.plan(
            prior.manager, execution_id="retry-generation", base=first.code_base_head,
            control=retry_parent,
            ticket_blob=git(
                control, "rev-parse", "HEAD:kanban/todo/T-1.md"
            ).stdout.strip(),
            remote="origin", remote_head=first.workspace_head,
        )
        current.intent.update({
            "predecessor_execution": first.execution_id,
            "predecessor_generation": prior.intent["generation"],
        })
        admit_binding(devlegate, current, preceding_execution=first.execution_id)
        current.prepare_handoff(prior, remote_head=first.workspace_head)
        devlegate._save_state("idle")
    second = replace(
        first, execution_id="retry-generation", control_head=retry_parent,
        resource_generation=current.intent["generation"],
    )
    ExecutionReportStore(control).write(second)
    (control / "kanban/todo/T-1.md").rename(review)
    git(control, "add", "-A")
    git(control, "commit", "-m", "publish retry generation")
    publication = git(control, "rev-parse", "HEAD").stdout.strip()
    from devlegate.runtime_store import ReportPublication

    with devlegate._lock():
        devlegate._save_state(
            "idle",
            publications=(ReportPublication(
                execution_id=second.execution_id,
                publication_commit=publication,
                report_blob=git(
                    control, "rev-parse",
                    f"{publication}:executions/T-1/{second.execution_id}.json",
                ).stdout.strip(),
                report_artifact=second.report_artifact,
                artifact_blob=(
                    git(
                        control, "rev-parse",
                        f"{publication}:{second.report_artifact}",
                    ).stdout.strip()
                    if second.report_artifact is not None else None
                ),
                publication_kind="review",
                reviewed_spec_blob=git(
                    control, "rev-parse", f"{publication}:kanban/review/T-1.md"
                ).stdout.strip(),
                checkpoint=second.workspace_head,
                code_base_head=second.code_base_head,
                control_head=second.control_head,
                conclusion="completed",
            ),),
        )

    review.rename(control / "kanban/accepted/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept retry generation")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    assert run_test_iteration(devlegate) == 0
    message = git(control, "log", "-1", "--format=%B").stdout
    assert "Devlegate-Execution: retry-generation" in message

def test_integrated_ticket_does_not_suppress_next_runnable_ticket(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = []

    def worker(workspace, _prompt, **_kwargs):
        calls.append(workspace.ticket_id)
        if workspace.ticket_id == "T-1":
            (workspace.path / "implementation.txt").write_text("worker change\n")
            return WorkerRunResult(
                0, None, WorkerClaim("completed", "implemented", (), ()), None
            )
        return WorkerRunResult(1, None, None, None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    control = next((state / "worktrees").glob("*/control"))
    (control / "kanban/todo/T-2.md").write_text(
        '---\n"type": "devlegate.ticket"\n"title": "Second"\n---\nwork\n'
    )
    git(control, "add", "kanban/todo/T-2.md")
    git(control, "commit", "-m", "add independent ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    assert run_test_iteration(devlegate) == 0
    review = control / "kanban/review/T-1.md"
    review.rename(control / "kanban/accepted/T-1.md")
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept first ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    assert run_test_iteration(devlegate) == 0
    assert (control / "kanban/done/T-1.md").is_file()
    assert run_test_iteration(devlegate) == 1
    assert calls == ["T-1", "T-2"]

def test_unchanged_empty_generation_remains_a_noop(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    control = next((state / "worktrees").glob("*/control"))
    (control / "kanban/todo/T-1.md").unlink()
    git(control, "add", "-A")
    git(control, "commit", "-m", "remove runnable ticket")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = []
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    assert run_test_iteration(devlegate) == 0
    assert run_test_iteration(devlegate) == 0
    assert calls == []

def test_persisted_agent_running_still_refuses_ordinary_restart(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_agent_running(devlegate, state)

    with pytest.raises(DevlegateError, match="unsafe execution stage"):
        run_test_iteration(devlegate)
    assert devlegate._state["phase"] == "agent_running"
    assert "execution_interruption_kind" not in devlegate._state

def test_check_reports_stranded_runtime_state_not_ready(tmp_path, monkeypatch, capsys):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_agent_running(devlegate, state)

    assert devlegate.check() == 1
    output = capsys.readouterr().out
    assert "FAIL  runtime state" in output
    assert "mutation-owner reconciliation is required" in output
    assert "\nReady." not in output

def test_check_reports_active_runtime_when_mutation_owner_is_live(
    tmp_path, monkeypatch, capsys
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_agent_running(devlegate, state)

    with devlegate._lock():
        monkeypatch.setattr(
            runtime.fcntl,
            "flock",
            lambda *_args: pytest.fail("check attempted to acquire mutation lock"),
        )
        assert devlegate.check() == 0
    output = capsys.readouterr().out
    assert "OK    runtime state" in output
    assert "mutation owner is active" in output
    assert "\nReady." in output

def test_mutation_owner_probe_reports_unlocked_without_acquiring(tmp_path, monkeypatch):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    monkeypatch.setattr(
        runtime.fcntl,
        "flock",
        lambda *_args: pytest.fail("probe attempted to acquire mutation lock"),
    )

    assert devlegate._mutation_owner_live() is False

@pytest.mark.parametrize(
    ("claim", "process_returncode", "egress_error", "conclusion"),
    [
        (WorkerClaim("completed", "done", (), ()), 0, None, "completed"),
        (None, 1, "worker failed", "failed"),
    ],
)
def test_zero_delta_stale_conclusions_are_historical_only(
    tmp_path, monkeypatch, claim, process_returncode, egress_error, conclusion
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)

    def stale_worker(_workspace, _prompt, **_kwargs):
        (working / "product-change.txt").write_text("product B\n")
        git(working, "add", "product-change.txt")
        git(working, "commit", "-m", "advance product")
        git(working, "push", "origin", "HEAD:main")
        return WorkerRunResult(
            process_returncode, None, claim, egress_error
        )

    monkeypatch.setattr(engine._workers, "run", stale_worker)
    assert run_test_iteration(engine) == 0
    pending = engine._state["automatic_retry"]
    control = next((state / "worktrees").glob("*/control"))
    ticket = control / "kanban/todo/T-1.md"
    assert ticket.is_file()
    assert not (control / "kanban/review/T-1.md").exists()
    old_report = ExecutionReportStore(control).read(
        "T-1", pending["stale_execution_id"]
    )
    assert old_report.result.conclusion == conclusion
    stale_publication = engine._runtime_store.publication(old_report.execution_id)
    assert stale_publication.publication_kind == "report-only"
    assert stale_publication.reviewed_spec_blob is None
    assert engine._runtime_store.disposition(old_report.execution_id) is None
    assert "T-1" not in engine._state.get("failed_executions", {})

    restarted = Devlegate(config)
    fresh_ids = []

    def fresh_worker(_workspace, _prompt, **_kwargs):
        fresh_ids.append(restarted._state["execution_id"])
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "rechecked", (), ()), None
        )

    monkeypatch.setattr(restarted._workers, "run", fresh_worker)
    assert run_test_iteration(restarted) == 0
    assert fresh_ids == [pending["fresh_execution_id"]]
    fresh_report = ExecutionReportStore(control).read("T-1", fresh_ids[0])
    assert fresh_report.code_base_head != old_report.code_base_head
    assert fresh_report.result.conclusion == "blocked"
    fresh_publication = restarted._runtime_store.publication(fresh_report.execution_id)
    assert fresh_publication.publication_kind == "review"
    assert "T-1" not in restarted._state.get("failed_executions", {})

def test_zero_delta_remote_only_descendant_is_safely_retried(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    alternate = tmp_path / "remote-advance"

    def worker(_workspace, _prompt, **_kwargs):
        git(working, "worktree", "add", "--detach", alternate, base)
        git(alternate, "config", "user.email", "test@example.com")
        git(alternate, "config", "user.name", "Test User")
        (alternate / "remote-change.txt").write_text("product B\n")
        git(alternate, "add", "remote-change.txt")
        git(alternate, "commit", "-m", "advance remote product")
        git(alternate, "push", "origin", "HEAD:main")
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "evidence absent", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 0
    pending = engine._state["automatic_retry"]
    assert git(working, "rev-parse", "HEAD").stdout.strip() == base
    assert pending["product_head"] != base

    restarted = Devlegate(config)
    fresh_bases = []

    def fresh_worker(_workspace, _prompt, **_kwargs):
        fresh_bases.append(restarted._state["execution_base_head"])
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "rechecked", (), ()), None
        )

    monkeypatch.setattr(restarted._workers, "run", fresh_worker)
    assert run_test_iteration(restarted) == 0
    assert fresh_bases == [pending["product_head"]]

def test_product_observation_does_not_use_stale_remote_tracking_ref(
    tmp_path, monkeypatch
):
    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    assert git(working, "rev-parse", "origin/main").stdout.strip() == base
    git(working, "config", "remote.origin.url", str(tmp_path / "offline-remote"))

    observation = engine._observe_product_generation(base)

    assert observation["classification"] == "unobservable"
    assert observation["remote_head"] == ""
    assert observation["stable"] is False

    (working / "local-change.txt").write_text("local change\n")
    git(working, "add", "local-change.txt")
    git(working, "commit", "-m", "local product change")
    ambiguous = engine._observe_product_generation(base)
    assert ambiguous["classification"] == "unsafe-local"
    assert ambiguous["remote_head"] == ""

def test_zero_delta_divergent_product_history_remains_reconciliation(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    engine = Devlegate(config)
    alternate = tmp_path / "alternate"

    def worker(_workspace, _prompt, **_kwargs):
        remote_url = git(working, "remote", "get-url", "origin").stdout.strip()
        git(working, "clone", "--no-local", remote_url, alternate)
        git(alternate, "switch", "--orphan", "divergent")
        git(alternate, "config", "user.email", "test@example.com")
        git(alternate, "config", "user.name", "Test User")
        (alternate / "divergent.txt").write_text("divergent\n")
        git(alternate, "add", "divergent.txt")
        git(alternate, "commit", "-m", "divergent product")
        divergent = git(alternate, "rev-parse", "HEAD").stdout.strip()
        git(alternate, "push", "--force", "origin", f"{divergent}:main")
        return WorkerRunResult(
            0, None, WorkerClaim("blocked", "evidence absent", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 1
    assert engine._state["reconciliation"]["status"] == "pending"
    assert engine._state.get("automatic_retry") is None

@pytest.mark.parametrize("published_before_restart", [False, True])
def test_resolving_reconciliation_restart_recovers_retained_report(
    tmp_path, monkeypatch, published_before_restart
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        (working / "dirty-product.txt").write_text("operator\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = dict(devlegate._state["reconciliation"])
    checkpoint = reconciliation["worker_checkpoint"]
    execution = next((state / "worktrees").glob("*/work/T-1"))
    if published_before_restart:
        fixture_publication(devlegate, execution, checkpoint)
    reconciliation["status"] = "resolving"
    reconciliation["resolution"] = "resume"
    devlegate._save_state("idle", reconciliation=reconciliation)
    (working / "dirty-product.txt").unlink()

    restarted = Devlegate(config)
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_args, **_kwargs: pytest.fail("worker reran")
    )
    assert run_test_iteration(restarted) == 0
    assert restarted._state["reconciliation"]["status"] == "resolved"
    assert restarted._state["reconciliation"]["resolution"] == "resume"
    assert (
        git(
            execution,
            "ls-remote",
            "origin",
            f"refs/heads/{reconciliation['execution_branch']}",
        ).stdout.split()[0]
        == checkpoint
    )
    assert (
        next((state / "worktrees").glob("*/control")) / "kanban/review/T-1.md"
    ).is_file()


def test_engine_reconciles_clean_product_without_operator_authorization(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        (working / "uncommitted-product.txt").write_text("operator work\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    evidence = reconciliation["evidence_ref"]
    (working / "product-b.txt").write_text("product B\n")
    git(working, "add", "uncommitted-product.txt", "product-b.txt")
    git(working, "commit", "-m", "commit product work")
    git(working, "push", "origin", "HEAD:main")
    target = git(working, "rev-parse", "HEAD").stdout.strip()

    with devlegate._lock(), pytest.raises(
        DevlegateError, match="eligible for automatic",
    ):
        devlegate._admit_operator_command(runtime.OperatorCommand(
            "unnecessary", "reconcile-authorize-product", "fingerprint", "T-1",
            onto=target, execution_id=reconciliation["execution_id"],
        ))
    assert not devlegate._state.get("transfer_progress")
    assert not devlegate._state.get("mutable_receipts")
    assert run_test_iteration(devlegate) == 0
    assert devlegate._state["reconciliation"]["status"] == "resolved"
    assert devlegate._state["phase"] == "agent_pending"
    assert devlegate._state["reconciliation"]["resolution"] == "update-base"
    assert devlegate._state["reconciliation"]["effective_base"] == target
    assert (
        git(working, "rev-parse", evidence).stdout.strip()
        == reconciliation["worker_checkpoint"]
    )
    execution = next((state / "worktrees").glob("*/work/T-1"))
    assert git(execution, "rev-parse", "HEAD^").stdout.strip() == target

def test_engine_dirty_product_blocks_automatic_reconciliation(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        (working / "uncommitted-product.txt").write_text("operator work\n")
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    execution = next((state / "worktrees").glob("*/work/T-1"))
    checkpoint = git(execution, "rev-parse", "HEAD").stdout.strip()
    with pytest.raises(DevlegateError, match="product checkout is dirty"):
        run_test_iteration(devlegate)
    assert devlegate._state["reconciliation"]["status"] == "pending"
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == checkpoint

def test_engine_reconciles_automatically_after_restoring_product_branch(
    tmp_path, monkeypatch,
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        git(working, "switch", "--detach", base)
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    reconciliation = devlegate._state["reconciliation"]
    evidence = reconciliation["evidence_ref"]
    git(working, "switch", "main")
    (working / "restored-product.txt").write_text("product B\n")
    git(working, "add", "restored-product.txt")
    git(working, "commit", "-m", "restore product branch")
    git(working, "push", "origin", "HEAD:main")
    assert run_test_iteration(devlegate) == 0
    assert devlegate._state["reconciliation"]["status"] == "resolved"
    assert devlegate._state["phase"] == "agent_pending"
    assert (
        git(working, "rev-parse", evidence).stdout.strip()
        == reconciliation["worker_checkpoint"]
    )

def test_engine_detached_product_blocks_automatic_reconciliation(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    base = git(working, "rev-parse", "HEAD").stdout.strip()

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker\n")
        git(working, "switch", "--detach", base)
        return WorkerRunResult(0, None, WorkerClaim("completed", "done", (), ()), None)

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 1
    execution = next((state / "worktrees").glob("*/work/T-1"))
    checkpoint = git(execution, "rev-parse", "HEAD").stdout.strip()
    with pytest.raises(DevlegateError, match="detached; expected branch"):
        run_test_iteration(devlegate)
    assert devlegate._state["reconciliation"]["status"] == "pending"
    assert git(execution, "rev-parse", "HEAD").stdout.strip() == checkpoint

def test_locked_agent_running_cannot_be_recovered(tmp_path, monkeypatch):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    persist_agent_running(devlegate, state)
    before = dict(devlegate._state)
    calls = []
    monkeypatch.setattr(
        devlegate._workers, "run", lambda *_args, **_kwargs: calls.append(True)
    )

    with devlegate._lock():
        with pytest.raises(DevlegateError, match="another devlegate instance"):
            devlegate.retry("T-1")

    assert devlegate._state == before
    assert calls == []

def test_incomplete_report_enters_review_and_preserves_remaining_work(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)
    calls = 0

    def worker(workspace, _prompt, **_kwargs):
        nonlocal calls
        calls += 1
        (workspace.path / "partial.txt").write_text("partial\n")
        return WorkerRunResult(
            0, None, WorkerClaim("incomplete", "more remains", ("finish",), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 0
    assert run_test_iteration(devlegate) == 0
    assert calls == 1
    control = next((state / "worktrees").glob("*/control"))
    assert not (control / "kanban/todo/T-1.md").exists()
    assert (control / "kanban/review/T-1.md").is_file()
    report = next((control / "executions/T-1").glob("*.json"))
    assert json.loads(report.read_text())["remaining"] == ["finish"]

def test_unchanged_prepared_generation_is_quiet(tmp_path):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    first = invoke(working, "--once", config=config)
    second = invoke(working, "--once", config=config)

    assert first.returncode == 1
    assert second.returncode == 0
    assert "execution workspace" not in second.stdout

def test_missing_checkout_resume_preserves_unrelated_registration(tmp_path):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    assert invoke(working, "--once", config=config).returncode == 1
    execution = next((state / "worktrees").glob("*/work/T-1"))
    unrelated = tmp_path / "unrelated"
    git(working, "worktree", "add", "--detach", unrelated, "HEAD")
    shutil.rmtree(execution)
    manager = ExecutionWorkspaceManager(
        working, state / "worktrees" / next(state.glob("worktrees/*")).name, "T-1"
    )

    registrations = manager._registrations()
    assert invoke(working, "--once", config=config).returncode == 0
    assert not execution.exists()
    assert manager._registrations() == registrations
    assert unrelated.resolve() in registrations

def test_first_creation_remains_bound_to_planned_product_head_if_product_moves(
    tmp_path, monkeypatch
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    base = git(working, "rev-parse", "HEAD").stdout.strip()
    key = next(state.glob("worktrees/*"))
    manager = ExecutionWorkspaceManager(working, key, "T-1")
    original_validate = manager._validate_base

    def move_product(planned):
        original_validate(planned)
        (working / "product-race.txt").write_text("moved\n")
        git(working, "add", "product-race.txt")
        git(working, "commit", "-m", "move product")

    monkeypatch.setattr(manager, "_validate_base", move_product)
    from resource_helpers import materialize_worktree

    workspace = materialize_worktree(manager, base)

    assert workspace.base_head == base
    assert workspace.head == base


def test_accepted_decision_refuses_relevant_change_even_when_restored(
    tmp_path, monkeypatch,
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    devlegate = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None
        )

    monkeypatch.setattr(devlegate._workers, "run", worker)
    assert run_test_iteration(devlegate) == 0
    control = next((state / "worktrees").glob("*/control"))
    accepted = control / "kanban/accepted/T-1.md"
    (control / "kanban/review/T-1.md").rename(accepted)
    git(control, "add", "-A")
    git(control, "commit", "-m", "accept implementation")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")
    original = accepted.read_text()
    accepted.write_text(original + "\nUnreviewed change.\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "change accepted specification")
    accepted.write_text(original)
    git(control, "add", "-A")
    git(control, "commit", "-m", "restore accepted specification")
    git(control, "push", "origin", "HEAD:refs/heads/devlegate/control")

    # Same final bytes do not exclude the intervening withdrawal of authority.
    with pytest.raises(
        DevlegateError,
        match=(
            "not applicable|no live ACCEPT relation|review disposition history"
        ),
    ):
        run_test_iteration(devlegate)
    assert not (control / "kanban/done/T-1.md").exists()


def test_review_observation_restart_and_accepted_resolution_cost(tmp_path, monkeypatch):
    from devlegate.execution_provenance import resolve_accepted_execution_report

    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    owner = Devlegate(config)

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "implemented", (), ()), None,
        )

    monkeypatch.setattr(owner._workers, "run", worker)
    assert run_test_iteration(owner) == 0
    execution_id = owner._state["execution_id"]
    control = owner.control_worktree

    def publish(message):
        git(control, "add", "-A")
        git(control, "commit", "-m", message)
        git(control, "push", "origin", "devlegate/control")
        return git(control, "rev-parse", "HEAD").stdout.strip()

    (control / "unrelated.txt").write_text("first\n")
    boundary = publish("advance before review decision")
    with owner._lock():
        owner.recovery_sync_control()
    observed = owner._runtime_store.review_observation(execution_id)
    publication = owner._runtime_store.publication(execution_id)
    assert observed[0] == boundary
    assert owner._runtime_store.disposition(execution_id) is None
    restarted = Devlegate(config)
    calls = []
    real = restarted._git_runtime

    def counting(repo, *args, **kwargs):
        calls.append(args)
        return real(repo, *args, **kwargs)

    monkeypatch.setattr(restarted, "_git_runtime", counting)
    with restarted._lock():
        before = restarted._runtime_store.observe()
        restarted._observe_review_dispositions(boundary)
        assert restarted._runtime_store.observe() == before
        assert not calls  # durable pending progress survives restart
        (control / "kanban/review/T-1.md").rename(
            control / "kanban/accepted/T-1.md",
        )
        decision_head = publish("accept exact reviewed subject")
        restarted.recovery_sync_control()
        decision = restarted._runtime_store.disposition(execution_id)
        assert decision.decision_commit == decision_head
        assert not any(
            item.startswith(f"{publication.publication_commit}..")
            for call in calls for item in call
        )
        _publication, report = restarted._published_report(execution_id)

        def historical_resolution():
            return resolve_accepted_execution_report(
                control, decision_head, boundary, [report],
                todo_path=restarted.todo_path, review_path=restarted.review_path,
                accepted_path=restarted.accepted_path,
                expected_branch=report.execution_branch,
                remote_head=report.workspace_head, runner=counting,
            )

        calls.clear()
        assert historical_resolution() == report
        old_count = len(calls)
        calls.clear()
        restarted._observe_review_dispositions(decision_head)
        assert not calls
        for _ in range(2):
            assert restarted._accepted_execution_report("T-1") == report
        new_count = len(calls)
        assert not any(
            "log" in call or "rev-list" in call
            for call in calls
        )
        assert new_count <= 12
        (control / "unrelated.txt").write_text("second\n")
        forward = publish("unrelated after acceptance")
        calls.clear()
        restarted._observe_review_dispositions(forward)
        forward_count = len(calls)
        assert not any("cat-file" in call for call in calls)
        assert forward_count <= 3
        assert restarted._runtime_store.disposition(execution_id).verified_through == (
            forward
        )
        assert restarted._accepted_execution_report("T-1") == report
    print(
        f"accepted same-head: historical single resolution={old_count} Git; "
        "two relation resolutions plus independent eligibility/ref proofs="
        f"{new_count} Git; "
        f"forward relation acquisition={forward_count} Git"
    )


@pytest.mark.parametrize("failed", [False, True])
@pytest.mark.parametrize("failure", ["lost-ack", "sql"])
def test_real_publication_relation_survives_unacknowledged_effect(
    tmp_path, monkeypatch, failed, failure,
):
    import sqlite3

    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    owner = Devlegate(config)
    captured = {}

    def worker(workspace, _prompt, **_kwargs):
        execution = owner._state["execution_id"]
        assert owner._runtime_store.publication(execution) is None
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return (
            WorkerRunResult(1, "worker transport failed", None, None) if failed
            else WorkerRunResult(
                0, None, WorkerClaim("completed", "implemented", (), (), "Detail.\n"),
                None,
            )
        )

    monkeypatch.setattr(owner._workers, "run", worker)
    finalize = owner._finalize_execution_lifecycle

    def unacknowledged(report, publication, *args, **kwargs):
        captured.update(report=report, publication=publication)
        assert owner._runtime_store.publication(report.execution_id) is None
        if failure == "sql":
            def fail_commit(_connection):
                raise sqlite3.OperationalError("injected publication settlement")

            monkeypatch.setattr(owner._runtime_store, "_commit", fail_commit)
            return finalize(report, publication, *args, **kwargs)
        raise DevlegateError("injected publication acknowledgement loss")

    monkeypatch.setattr(owner, "_finalize_execution_lifecycle", unacknowledged)
    with pytest.raises(DevlegateError, match="injected publication"):
        run_test_iteration(owner)
    report, publication = captured["report"], captured["publication"]
    assert owner._runtime_store.publication(report.execution_id) is None
    unsettled = owner._runtime_store.load()
    assert unsettled["phase"] == "agent_running"
    assert unsettled["execution_stage"] == "lifecycle"
    assert unsettled["pending_execution_report"]["execution_id"] == report.execution_id
    control = owner.control_worktree
    (control / "later-control.txt").write_text("published after lost acknowledgement\n")
    git(control, "add", "-A")
    git(control, "commit", "-m", "later canonical descendant")
    decided = not failed and failure == "lost-ack"
    if decided:
        git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
        git(control, "commit", "-m", "accept before publication acknowledgement")
    git(control, "push", "origin", "devlegate/control")
    later = git(control, "rev-parse", "HEAD").stdout.strip()
    assert later != publication.commit
    restarted = Devlegate(config)
    monkeypatch.setattr(
        restarted._workers, "run", lambda *_a, **_k: pytest.fail("duplicate worker"),
    )
    assert run_test_iteration(restarted) == int(failed)
    retained = restarted._runtime_store.publication(report.execution_id)
    assert retained.publication_commit == publication.commit
    assert retained.report_blob == git(
        control, "rev-parse",
        f"{publication.commit}:executions/T-1/{report.execution_id}.json",
    ).stdout.strip()
    assert retained.control_head == restarted._execution_admission().admitted_control
    assert retained.publication_kind == ("report-only" if failed else "review")
    assert (retained.reviewed_spec_blob is None) == failed
    if report.report_artifact is not None:
        assert retained.artifact_blob == git(
            control, "rev-parse", f"{publication.commit}:{report.report_artifact}",
        ).stdout.strip()
    decision = restarted._runtime_store.disposition(report.execution_id)
    if decided:
        assert decision.disposition == "accept"
        assert decision.decision_commit == later
    else:
        assert decision is None


@pytest.mark.parametrize(("alteration", "failed"), [
    ("report", False), ("report", True), ("artifact", False),
    ("spec", False), ("spec", True), ("unrelated", False), ("unrelated", True),
])
def test_real_publication_refuses_hook_altered_effect(
    tmp_path, monkeypatch, failed, alteration,
):
    import sys

    working, config, _state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    owner = Devlegate(config)
    control = owner.control_worktree
    original_remote = git(
        control, "rev-parse", "refs/remotes/origin/devlegate/control",
    ).stdout.strip()

    def worker(workspace, _prompt, **_kwargs):
        (workspace.path / "implementation.txt").write_text("worker change\n")
        return (
            WorkerRunResult(1, "worker transport failed", None, None) if failed
            else WorkerRunResult(
                0, None, WorkerClaim("completed", "implemented", (), (), "Detail.\n"),
                None,
            )
        )

    monkeypatch.setattr(owner._workers, "run", worker)
    apply = owner._apply_lifecycle_once
    hooks = tmp_path / "effect-hooks"
    hooks.mkdir()
    captured = {}

    def altered_commit(report, **kwargs):
        captured["report"] = report
        path = {
            "report": f"executions/T-1/{report.execution_id}.json",
            "artifact": report.report_artifact,
            "spec": f"kanban/{'todo' if failed else 'review'}/T-1.md",
            "unrelated": "unexpected.txt",
        }[alteration]
        # A real effective pre-commit hook changes the staged effect and leaves
        # a clean checkout. The report retains its execution/admission IDs but
        # changes the outcome text, which identity-only checks would accept.
        change = (
            "path.read_text().replace('implemented', 'altered summary')"
            ".replace('worker transport failed', 'altered failure')"
            if alteration == "report"
            else "(path.read_text() if path.exists() else '') + 'hook alteration\\n'"
        )
        hook = hooks / "pre-commit"
        hook.write_text(
            f"#!{sys.executable}\n"
            "from pathlib import Path\nimport subprocess\n"
            f"path = Path({path!r})\n"
            f"path.write_text({change})\n"
            "subprocess.run(['git', 'add', '--', str(path)], check=True)\n"
        )
        hook.chmod(0o755)
        git(control, "config", "core.hooksPath", hooks)
        return apply(report, **kwargs)

    monkeypatch.setattr(owner, "_apply_lifecycle_once", altered_commit)
    with pytest.raises(DevlegateError, match="not the exact lifecycle mutation"):
        run_test_iteration(owner)
    report = captured["report"]
    assert git(control, "status", "--porcelain").stdout == ""
    assert git(
        control, "ls-remote", "origin", "refs/heads/devlegate/control",
    ).stdout.split()[0] == original_remote
    assert owner._runtime_store.publication(report.execution_id) is None
    assert owner._runtime_store.disposition(report.execution_id) is None
    pending = owner._runtime_store.load()
    assert pending["execution_stage"] == "lifecycle"
    assert pending["pending_execution_report"] == report.as_dict()
    with pytest.raises(DevlegateError, match="no retained report publication"):
        owner._published_report(report.execution_id)
    # Restart must refuse the nonexact local effect too, without replacing the
    # pending report or pushing a manufactured successful acknowledgement.
    restarted = Devlegate(config)
    with pytest.raises(DevlegateError, match="not the exact lifecycle mutation"):
        run_test_iteration(restarted)
    assert restarted._runtime_store.publication(report.execution_id) is None
