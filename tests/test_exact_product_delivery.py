# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Exact post-ACCEPT product identities against a real bare remote."""

import json
import sqlite3

import pytest
from _control_support import (
    Devlegate,
    DevlegateError,
    WorkerClaim,
    WorkerRunResult,
    control_fixture,
    git,
    invoke,
    run_test_iteration,
    state_payload,
)
from test_rework_handoff import publish_rework

import devlegate.runtime as runtime
from devlegate.execution_result import ExecutionReportStore
from devlegate.git import GitAncestryError
from devlegate.resource_binding import ResourceBinding


def accepted_execution(
    tmp_path, monkeypatch, *, zero=False, multiple=False, advance_base=False,
):
    working, config, state = control_fixture(tmp_path)
    assert invoke(working, "control", "init", config=config).returncode == 0
    monkeypatch.chdir(working)
    if advance_base:
        (working / "admitted-base.txt").write_text("base\n")
        git(working, "add", "admitted-base.txt")
        git(working, "commit", "-m", "advance before implementation admission")
        git(working, "push", "origin", "main")
    engine = Devlegate(config)
    intermediate = []

    def worker(workspace, _prompt, **_kwargs):
        if not zero:
            name = "last.txt" if intermediate or not multiple else "first.txt"
            (workspace.path / name).write_text(name + "\n")
        return WorkerRunResult(
            0, None, WorkerClaim("completed", "exact candidate", (), ()), None
        )

    monkeypatch.setattr(engine._workers, "run", worker)
    assert run_test_iteration(engine) == 0
    control = engine.control_worktree
    if multiple:
        prior = ExecutionReportStore(control).read("T-1", engine._state["execution_id"])
        intermediate.append(prior.workspace_head)
        publish_rework(engine, prior)
        assert run_test_iteration(engine) == 0
    report_path = control / "executions/T-1" / f"{engine._state['execution_id']}.json"
    report_bytes = report_path.read_bytes()
    report = json.loads(report_bytes)
    git(control, "mv", "kanban/review/T-1.md", "kanban/accepted/T-1.md")
    git(control, "commit", "-m", "accept exact execution")
    git(control, "push", "origin", "devlegate/control")
    return engine, working, state, report_path, report_bytes, report, intermediate


@pytest.mark.parametrize(
    "position", [
        "base", "aggregate", "superseded", "equal", "forward", "zero", "zero-forward",
    ],
)
def test_exact_product_positions(tmp_path, monkeypatch, position):
    engine, working, state, path, original, report, between = accepted_execution(
        tmp_path, monkeypatch, zero=position.startswith("zero"),
        multiple=position in {"aggregate", "superseded"},
    )
    base, head = report["code_base_head"], report["workspace_head"]
    product = base
    if position == "superseded":
        product = between[0]
    elif position in {"equal", "forward", "zero-forward"}:
        product = head
    if position in {"forward", "zero-forward"}:
        product = git(
            working, "commit-tree", f"{head}^{{tree}}", "-p", head,
            "-m", "independent forward advance",
        ).stdout.strip()
    if product != base:
        git(working, "push", "origin", f"{product}:refs/heads/main")

    pushes = []
    original_push = runtime.push_refs

    def count_push(repo, remote, refspec, **kwargs):
        if repo == working and refspec.endswith(":refs/heads/main"):
            pushes.append((refspec, kwargs["options"]))
        return original_push(repo, remote, refspec, **kwargs)

    monkeypatch.setattr(runtime, "push_refs", count_push)
    if position == "superseded":
        # A previous reviewed aggregate is a sibling of H, not an intermediate
        # product ancestor. Its independent installation cannot authorize a
        # replacement of exact accepted H by reconciliation or force-push.
        with pytest.raises(
            DevlegateError, match="incompatible with the exact accepted",
        ):
            run_test_iteration(engine)
        assert not pushes
        assert path.read_bytes() == original
        assert (engine.control_worktree / "kanban/accepted/T-1.md").is_file()
        return
    assert run_test_iteration(engine) == 0
    expected = head if position in {"base", "aggregate"} else product
    observed = git(working, "ls-remote", "origin", "refs/heads/main").stdout.split()[0]
    assert observed == expected
    assert pushes == (
        [(f"{head}:refs/heads/main", (
            f"--force-with-lease=refs/heads/main:{product}",
        ))]
        if position in {"base", "aggregate"} else []
    )
    assert path.read_bytes() == original
    assert (engine.control_worktree / "kanban/done/T-1.md").is_file()
    assert engine._runtime_store.open_cycle("T-1") is None
    assert state_payload(state).get("delivery") is None
    assert git(working, "rev-list", "--merges", "--all").stdout == ""
    if position == "aggregate":
        assert git(working, "rev-list", "--parents", "-1", head).stdout.split() == [
            head, base,
        ]
        assert git(working, "rev-list", f"{base}..{head}").stdout.split() == [head]


def test_control_done_proof_rejects_an_additional_parent(tmp_path, monkeypatch):
    engine, working, _state, _path, _original, report, _between = accepted_execution(
        tmp_path, monkeypatch,
    )
    parent = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    assert run_test_iteration(engine) == 0
    control = engine.control_worktree
    done = git(control, "rev-parse", "HEAD").stdout.strip()
    assert engine._accepted_integration_commit_is_exact(done, "T-1", parent)
    forged = git(
        control, "commit-tree", f"{done}^{{tree}}", "-p", parent,
        "-p", report["code_base_head"], "-m", "extra-parent DONE",
    ).stdout.strip()
    assert not engine._accepted_integration_commit_is_exact(forged, "T-1", parent)
    canonical = git(
        control, "ls-remote", "origin", "refs/heads/devlegate/control",
    ).stdout.split()[0]
    assert canonical == done


def test_unknown_product_ancestry_preserves_exact_pending_subject(
    tmp_path, monkeypatch,
):
    engine, working, state, _path, _original, report, _between = accepted_execution(
        tmp_path, monkeypatch,
    )
    integrate = engine._integrate_accepted

    def interrupt(*_args, **_kwargs):
        raise SystemExit("before product observation")

    monkeypatch.setattr(engine, "_integrate_accepted", interrupt)
    with pytest.raises(SystemExit, match="before product observation"):
        run_test_iteration(engine)
    pending = state_payload(state)["delivery"]
    monkeypatch.setattr(engine, "_integrate_accepted", integrate)
    ancestry = runtime.is_ancestor

    def unavailable(repo, ancestor, descendant, **kwargs):
        if repo == working and (ancestor, descendant) == (
            report["code_base_head"], report["workspace_head"],
        ):
            raise GitAncestryError("object observation unavailable")
        return ancestry(repo, ancestor, descendant, **kwargs)

    monkeypatch.setattr(runtime, "is_ancestor", unavailable)
    monkeypatch.setattr(
        runtime, "push_refs",
        lambda *_a, **_k: pytest.fail("unknown ancestry published"),
    )
    with pytest.raises(DevlegateError, match="product history could not be observed"):
        run_test_iteration(engine)
    assert state_payload(state)["delivery"] == pending
    assert (engine.control_worktree / "kanban/accepted/T-1.md").is_file()
    observed = git(working, "ls-remote", "origin", "refs/heads/main").stdout.split()[0]
    assert observed == report["code_base_head"]


def test_same_tree_is_not_exact_accepted_checkpoint(tmp_path, monkeypatch):
    engine, working, state, _path, _original, report, _between = accepted_execution(
        tmp_path, monkeypatch,
    )
    base, head = report["code_base_head"], report["workspace_head"]
    other = git(
        working, "commit-tree", f"{head}^{{tree}}", "-p", base,
        "-m", "same tree but not reviewed H",
    ).stdout.strip()
    assert other != head
    assert git(working, "rev-parse", f"{other}^{{tree}}").stdout == git(
        working, "rev-parse", f"{head}^{{tree}}",
    ).stdout
    git(working, "push", "origin", f"{other}:refs/heads/main")
    with pytest.raises(DevlegateError, match="incompatible with the exact accepted"):
        run_test_iteration(engine)
    observed = git(working, "ls-remote", "origin", "refs/heads/main").stdout.split()[0]
    assert observed == other
    assert state_payload(state)["delivery"]["execution_id"] == (
        report["execution_id"]
    )
    assert (engine.control_worktree / "kanban/accepted/T-1.md").is_file()
    assert git(working, "rev-list", "--merges", "--all").stdout == ""


@pytest.mark.parametrize(
    "evidence",
    ["intact", "worker-missing", "candidate-unavailable", "wrong-generation"],
)
def test_disposable_checkout_is_not_delivery_authority(tmp_path, monkeypatch, evidence):
    engine, working, state, _path, _original, report, _between = accepted_execution(
        tmp_path, monkeypatch,
    )
    binding = ResourceBinding.for_execution(
        engine.recovery_workspace_manager("T-1"), report["execution_id"],
    )
    # Remove the disposable original through Git. Independent SQLite admission,
    # worker attempts, candidate publication and control evidence remain.
    git(working, "worktree", "remove", binding.manager.path)
    if evidence != "intact":
        if evidence == "candidate-unavailable":
            git(working, "push", "origin", f":{report['publication_ref']}")
        else:
            # Normal SQL cannot erase or reattribute this immutable observation.
            # Then model storage corruption, restoring the exact schema so the
            # downstream native-evidence check, rather than schema validation,
            # must refuse delivery. No legacy file evidence is manufactured.
            with sqlite3.connect(engine._runtime_store.path) as connection:
                action = ("UPDATE worker_attempt SET generation = ? "
                          "WHERE execution_id = ?"
                          if evidence == "wrong-generation" else
                          "DELETE FROM worker_attempt WHERE execution_id = ?")
                parameters = (("0" * 64, report["execution_id"])
                              if evidence == "wrong-generation" else
                              (report["execution_id"],))
                with pytest.raises(sqlite3.IntegrityError):
                    connection.execute(action, parameters)
                trigger = ("worker_attempt_transition" if evidence == "wrong-generation"
                           else "worker_attempt_no_delete")
                [definition] = connection.execute(
                    "SELECT sql FROM sqlite_master WHERE name = ?", (trigger,),
                ).fetchone()
                connection.execute(f"DROP TRIGGER {trigger}")
                connection.execute(action, parameters)
                connection.execute(definition)
        with pytest.raises(
            DevlegateError, match="admission is missing|resource differs|disappeared",
        ):
            run_test_iteration(engine)
        observed = git(
            working, "ls-remote", "origin", "refs/heads/main",
        ).stdout.split()[0]
        assert observed == report["code_base_head"]
        assert (engine.control_worktree / "kanban/accepted/T-1.md").is_file()
        assert state_payload(state)["delivery"]["execution_id"] == (
            report["execution_id"]
        )
    else:
        assert run_test_iteration(engine) == 0
        observed = git(
            working, "ls-remote", "origin", "refs/heads/main",
        ).stdout.split()[0]
        assert observed == report["workspace_head"]
        assert (engine.control_worktree / "kanban/done/T-1.md").is_file()
        assert engine._runtime_store.open_cycle("T-1") is None


def test_observed_rewind_cannot_republish_accepted_checkpoint(tmp_path, monkeypatch):
    engine, working, state, _path, _original, report, _between = accepted_execution(
        tmp_path, monkeypatch, advance_base=True,
    )
    # Cut after actual acceptance admission so replay owns the original subject.
    integrate = engine._integrate_accepted

    def interrupt(*_args, **_kwargs):
        raise SystemExit("before product observation")

    monkeypatch.setattr(engine, "_integrate_accepted", interrupt)
    with pytest.raises(SystemExit, match="before product observation"):
        run_test_iteration(engine)
    pending = state_payload(state)["delivery"]
    monkeypatch.setattr(engine, "_integrate_accepted", integrate)
    base = report["code_base_head"]
    rewind = git(working, "rev-parse", f"{base}^").stdout.strip()
    git(
        working, "push", "origin", f"{rewind}:refs/heads/main",
        f"--force-with-lease=refs/heads/main:{base}",
    )
    with pytest.raises(
        DevlegateError, match="before or diverged from the accepted base",
    ):
        run_test_iteration(engine)
    observed = git(working, "ls-remote", "origin", "refs/heads/main").stdout.split()[0]
    assert observed == rewind
    assert state_payload(state)["delivery"] == pending
    assert (engine.control_worktree / "kanban/accepted/T-1.md").is_file()
    assert not (engine.control_worktree / "kanban/done/T-1.md").exists()


def test_cleanup_refusal_preserves_wip_after_exact_done(tmp_path, monkeypatch):
    engine, working, state, _path, _original, report, _between = accepted_execution(
        tmp_path, monkeypatch,
    )
    binding = ResourceBinding.for_execution(
        engine.recovery_workspace_manager("T-1"), report["execution_id"],
    )
    wip = binding.manager.path / "last.txt"
    wip.write_text("post-review WIP to preserve\n")
    assert run_test_iteration(engine) == 0
    assert wip.read_text() == "post-review WIP to preserve\n"
    assert (engine.control_worktree / "kanban/done/T-1.md").is_file()
    assert engine._runtime_store.open_cycle("T-1") is None
    assert state_payload(state).get("delivery") is None
    product = git(working, "ls-remote", "origin", "refs/heads/main").stdout
    done = git(engine.control_worktree, "rev-parse", "HEAD").stdout
    monkeypatch.setattr(
        runtime, "push_refs",
        lambda *_args, **_kwargs: pytest.fail("completed delivery replayed"),
    )
    assert run_test_iteration(engine) == 0
    assert git(working, "ls-remote", "origin", "refs/heads/main").stdout == product
    assert git(engine.control_worktree, "rev-parse", "HEAD").stdout == done
    assert wip.read_text() == "post-review WIP to preserve\n"


@pytest.mark.parametrize("already_in_product", [False, True])
@pytest.mark.parametrize("disposable_resources", ["local-ref", "absent"])
def test_local_ref_cannot_substitute_for_candidate_publication(
    tmp_path, monkeypatch, already_in_product, disposable_resources,
):
    engine, working, state, _path, _original, report, _between = accepted_execution(
        tmp_path, monkeypatch,
    )
    head = report["workspace_head"]
    if already_in_product:
        git(working, "push", "origin", f"{head}:refs/heads/main")
    candidate_ref = report["publication_ref"]
    git(
        working, "push", "origin", f":{candidate_ref}",
        f"--force-with-lease={candidate_ref}:{head}",
    )
    local_ref = f"refs/heads/{report['execution_branch']}"
    assert git(working, "rev-parse", local_ref).stdout.strip() == head
    if disposable_resources == "absent":
        binding = ResourceBinding.for_execution(
            engine.recovery_workspace_manager("T-1"), report["execution_id"],
        )
        git(working, "worktree", "remove", binding.manager.path)
        git(working, "update-ref", "-d", local_ref, head)
    original_push = runtime.push_refs

    def control_only(repo, remote, refspec, **kwargs):
        if refspec.endswith(":refs/heads/main"):
            pytest.fail("missing candidate publication pushed product")
        return original_push(repo, remote, refspec, **kwargs)

    monkeypatch.setattr(runtime, "push_refs", control_only)
    if already_in_product:
        # Only the control publication remains; no candidate republish is needed.
        assert run_test_iteration(engine) == 0
        assert (engine.control_worktree / "kanban/done/T-1.md").is_file()
    else:
        with pytest.raises(DevlegateError, match="disappeared or was replaced"):
            run_test_iteration(engine)
        assert state_payload(state)["delivery"]["execution_id"] == (
            report["execution_id"]
        )
        assert (engine.control_worktree / "kanban/accepted/T-1.md").is_file()
        observed = git(
            working, "ls-remote", "origin", "refs/heads/main",
        ).stdout.split()[0]
        assert observed == report["code_base_head"]


@pytest.mark.parametrize("cut", [
    "intent", "product-reply", "settlement", "local-done", "done-reply",
])
def test_native_delivery_real_effect_cuts_converge(tmp_path, monkeypatch, cut):
    engine, working, state, path, original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    counts = {"product": 0, "done": 0, "commit": 0}
    push = runtime.push_refs
    commit = runtime.git_commit
    save = engine._save_state
    interrupted = False

    def counted_push(repo, remote, refspec, **kwargs):
        nonlocal interrupted
        result = push(repo, remote, refspec, **kwargs)
        if not refspec.endswith((":refs/heads/main", ":refs/heads/devlegate/control")):
            return result
        effect = "product" if refspec.endswith(":refs/heads/main") else "done"
        counts[effect] += result.returncode == 0
        if not interrupted and cut == {
            "product": "product-reply", "done": "done-reply",
        }[effect]:
            interrupted = True
            raise SystemExit(cut)
        return result

    def counted_commit(repo, message, **kwargs):
        nonlocal interrupted
        result = commit(repo, message, **kwargs)
        counts["commit"] += result.returncode == 0
        if not interrupted and cut == "local-done":
            interrupted = True
            raise SystemExit(cut)
        return result

    def cut_save(phase, **fields):
        nonlocal interrupted
        save(phase, **fields)
        update = fields.get("delivery_update")
        if update is not None and not interrupted and (
            (cut == "intent" and update.product_expected_old is not None)
            or (cut == "settlement" and update.product_settled_tip is not None)
        ):
            interrupted = True
            raise SystemExit(cut)

    monkeypatch.setattr(runtime, "push_refs", counted_push)
    monkeypatch.setattr(runtime, "git_commit", counted_commit)
    monkeypatch.setattr(engine, "_save_state", cut_save)
    with pytest.raises(SystemExit, match=cut):
        run_test_iteration(engine)
    pending = state_payload(state)["delivery"]
    assert pending["execution_id"] == report["execution_id"]
    assert pending["product_expected_old"] == report["code_base_head"]
    if cut in {"settlement", "local-done", "done-reply"}:
        assert pending["product_settled_tip"] == report["workspace_head"]
    restarted = Devlegate(engine.env_file)
    assert run_test_iteration(restarted) == 0
    assert counts == {"product": 1, "done": 1, "commit": 1}
    assert state_payload(state).get("delivery") is None
    assert restarted._runtime_store.open_cycle("T-1") is None
    assert path.read_bytes() == original
    with sqlite3.connect(restarted._runtime_store.path) as connection:
        row = connection.execute(
            "SELECT d.completed, p.code_base_head, p.checkpoint, d.done_commit "
            "FROM delivery d JOIN report_publication p USING (execution_id)",
        ).fetchone()
        assert row[:3] == (1, report["code_base_head"], report["workspace_head"])
        assert row[3] == git(
            restarted.control_worktree, "rev-parse", "HEAD",
        ).stdout.strip()


@pytest.mark.parametrize("zero_forward", [False, True])
def test_native_settled_product_rewind_refuses_republication(
    tmp_path, monkeypatch, zero_forward,
):
    engine, working, state, _path, _original, report, _ = accepted_execution(
        tmp_path, monkeypatch, zero=zero_forward,
    )
    product_tip = report["workspace_head"]
    if zero_forward:
        product_tip = git(
            working, "commit-tree", f"{product_tip}^{{tree}}", "-p", product_tip,
            "-m", "forward zero-delta settlement",
        ).stdout.strip()
        git(working, "push", "origin", f"{product_tip}:refs/heads/main")
    complete = engine._complete_accepted

    def cut(*_args):
        raise SystemExit("before DONE")

    monkeypatch.setattr(engine, "_complete_accepted", cut)
    with pytest.raises(SystemExit, match="before DONE"):
        run_test_iteration(engine)
    pending = state_payload(state)["delivery"]
    assert pending["product_settled_tip"] == product_tip
    git(working, "push", "origin", f"{report['code_base_head']}:refs/heads/main",
        f"--force-with-lease=refs/heads/main:{product_tip}")
    monkeypatch.setattr(engine, "_complete_accepted", complete)
    monkeypatch.setattr(runtime, "push_refs", lambda *_a, **_k: (
        pytest.fail("republication")
    ))
    restarted = Devlegate(engine.env_file)
    with pytest.raises(DevlegateError, match="rewritten or rewound"):
        run_test_iteration(restarted)
    assert state_payload(state)["delivery"] == pending
    assert (engine.control_worktree / "kanban/accepted/T-1.md").is_file()


def test_native_product_intent_refuses_stale_owner_revision(tmp_path, monkeypatch):
    engine, working, state, _path, _original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    observe = runtime.remote_ref
    stale = False

    def competing_revision(repo, remote, ref, **kwargs):
        nonlocal stale
        result = observe(repo, remote, ref, **kwargs)
        if (repo == working and ref == "refs/heads/main"
                and engine._state.get("delivery") is not None and not stale):
            engine._runtime_store.replace(engine._state)
            stale = True
        return result

    monkeypatch.setattr(runtime, "remote_ref", competing_revision)
    monkeypatch.setattr(runtime, "push_refs", lambda *_a, **_k: (
        pytest.fail("stale owner published an effect")
    ))
    with pytest.raises(
        DevlegateError, match="generation changed before operational commit",
    ):
        run_test_iteration(engine)
    assert stale
    pending = state_payload(state)["delivery"]
    assert pending["execution_id"] == report["execution_id"]
    assert pending["product_expected_old"] is None
    assert pending["product_settled_tip"] is None


@pytest.mark.parametrize("fetched", ["rewind", "divergent", "unknown", "forward"])
def test_actual_product_sync_fetch_must_extend_settlement(
    tmp_path, monkeypatch, fetched,
):
    engine, working, state, path, original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    base, head = report["code_base_head"], report["workspace_head"]
    replacement = base if fetched == "rewind" else git(
        working, "commit-tree", f"{base}^{{tree}}", "-p",
        base if fetched == "divergent" else head, "-m", "concurrent product change",
    ).stdout.strip()
    control_parent = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    binding = ResourceBinding.for_execution(
        engine.recovery_workspace_manager("T-1"), report["execution_id"],
    )
    wip = binding.manager.path / "unreviewed.txt"
    wip.write_text("preserve WIP\n")
    fetch, push, ancestry = runtime.fetch_ref, runtime.push_refs, runtime.is_ancestor
    changed = False
    publications = []

    def replace_before_fetch(repo, remote, branch, **kwargs):
        nonlocal changed
        pending = state_payload(state).get("delivery")
        if (repo == working and branch == "main" and pending is not None
                and pending["product_settled_tip"] is not None and not changed):
            assert pending["product_settled_tip"] == head
            assert git(working, "rev-parse", "HEAD").stdout.strip() == base
            git(working, "push", "origin", f"{replacement}:refs/heads/main",
                f"--force-with-lease=refs/heads/main:{head}")
            changed = True
        return fetch(repo, remote, branch, **kwargs)

    def counted_push(repo, remote, refspec, **kwargs):
        publications.append(refspec)
        return push(repo, remote, refspec, **kwargs)

    def observed_ancestry(repo, old, new, **kwargs):
        if fetched == "unknown" and changed and (old, new) == (head, replacement):
            raise GitAncestryError("fetched lineage unavailable")
        return ancestry(repo, old, new, **kwargs)

    monkeypatch.setattr(runtime, "fetch_ref", replace_before_fetch)
    monkeypatch.setattr(runtime, "push_refs", counted_push)
    monkeypatch.setattr(runtime, "is_ancestor", observed_ancestry)
    if fetched == "forward":
        assert run_test_iteration(engine) == 0
        assert engine._runtime_store.open_cycle("T-1") is None
        assert (engine.control_worktree / "kanban/done/T-1.md").is_file()
        assert git(working, "rev-parse", "HEAD").stdout.strip() == replacement
    else:
        with pytest.raises(DevlegateError, match="fetched product settlement lineage"):
            run_test_iteration(engine)
        pending = state_payload(state)["delivery"]
        assert pending["execution_id"] == report["execution_id"]
        assert pending["product_settled_tip"] == head
        assert pending["done_commit"] is None
        assert engine._runtime_store.open_cycle("T-1") is not None
        assert git(working, "rev-parse", "HEAD").stdout.strip() == base
        assert git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip() == (
            control_parent
        )
        assert not (engine.control_worktree / "kanban/done/T-1.md").exists()
    assert changed
    assert git(working, "ls-remote", "origin", "refs/heads/main").stdout.split()[0] == (
        replacement
    )
    assert publications.count(f"{head}:refs/heads/main") == 1
    assert len(publications) == (2 if fetched == "forward" else 1)
    assert wip.read_text() == "preserve WIP\n"
    assert path.read_bytes() == original


@pytest.mark.parametrize("alteration", [
    "trailerless", "missing-execution", "missing-checkpoint", "wrong-execution",
    "wrong-checkpoint", "conflicting-execution", "conflicting-checkpoint",
])
def test_local_done_commit_hook_cannot_change_exact_attribution(
    tmp_path, monkeypatch, alteration,
):
    engine, working, state, path, original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    control = engine.control_worktree
    parent = git(control, "rev-parse", "HEAD").stdout.strip()
    execution = f"Devlegate-Execution: {report['execution_id']}"
    checkpoint = f"Devlegate-Checkpoint: {report['workspace_head']}"
    replacements = {
        "trailerless": ((execution, ""), (checkpoint, "")),
        "missing-execution": ((execution, ""),),
        "missing-checkpoint": ((checkpoint, ""),),
        "wrong-execution": ((execution, "Devlegate-Execution: other"),),
        "wrong-checkpoint": ((checkpoint, f"Devlegate-Checkpoint: {'0' * 40}"),),
        "conflicting-execution": (
            (execution, execution + "\nDevlegate-Execution: other"),
        ),
        "conflicting-checkpoint": ((checkpoint, checkpoint +
                                    f"\nDevlegate-Checkpoint: {'0' * 40}"),),
    }[alteration]
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "commit-msg"
    hook.write_text(
        "#!/usr/bin/env python3\nimport pathlib, sys\n"
        "p = pathlib.Path(sys.argv[1])\nm = p.read_text()\n"
        f"for old, new in {replacements!r}:\n    m = m.replace(old, new)\n"
        "p.write_text(m)\n",
    )
    hook.chmod(0o755)
    git(control, "config", "core.hooksPath", hooks)
    pushes = []
    push = runtime.push_refs

    def counted_push(repo, remote, refspec, **kwargs):
        pushes.append(refspec)
        return push(repo, remote, refspec, **kwargs)

    monkeypatch.setattr(runtime, "push_refs", counted_push)
    with pytest.raises(
        DevlegateError, match="created accepted integration commit is not exact",
    ):
        run_test_iteration(engine)
    invalid = git(control, "rev-parse", "HEAD").stdout.strip()
    assert invalid != parent
    assert engine._accepted_integration_commit_is_exact(invalid, "T-1", parent)
    pending = state_payload(state)["delivery"]
    assert pending["control_predecessor"] == parent
    assert pending["done_commit"] is None
    assert pending["product_settled_tip"] == report["workspace_head"]
    # Local commit recovery must apply the identical modern proof, including
    # when the target was never durably admitted because the hook corrupted it.
    with pytest.raises(DevlegateError, match="ambiguous"):
        engine._complete_accepted("T-1", parent)
    with pytest.raises(DevlegateError):
        run_test_iteration(Devlegate(engine.env_file))
    assert state_payload(state)["delivery"] == pending
    assert engine._runtime_store.open_cycle("T-1") is not None
    assert git(
        control, "ls-remote", "origin", "refs/heads/devlegate/control",
    ).stdout.split()[0] == parent
    assert pushes == [f"{report['workspace_head']}:refs/heads/main"]
    assert git(
        working, "ls-remote", "origin", "refs/heads/main",
    ).stdout.split()[0] == report["workspace_head"]
    assert path.read_bytes() == original


@pytest.mark.parametrize("canonical_done", [False, True])
@pytest.mark.parametrize("dirty", [False, True])
def test_product_contradiction_after_done_cut_only_acknowledges_canonical_effect(
    tmp_path, monkeypatch, canonical_done, dirty,
):
    engine, working, state, _path, _original, report, _ = accepted_execution(
        tmp_path, monkeypatch,
    )
    binding = ResourceBinding.for_execution(
        engine.recovery_workspace_manager("T-1"), report["execution_id"],
    )
    wip = binding.manager.path / "unreviewed.txt"
    if dirty:
        wip.write_text("retain after contradiction\n")
    push, commit = runtime.push_refs, runtime.git_commit
    counts = {"product": 0, "done": 0, "commit": 0}

    def cut_push(repo, remote, refspec, **kwargs):
        result = push(repo, remote, refspec, **kwargs)
        if result.returncode == 0:
            if refspec.endswith(":refs/heads/main"):
                counts["product"] += 1
            if refspec.endswith(":refs/heads/devlegate/control"):
                counts["done"] += 1
                if canonical_done:
                    raise SystemExit("DONE cut")
        return result

    def cut_commit(repo, message, **kwargs):
        result = commit(repo, message, **kwargs)
        counts["commit"] += result.returncode == 0
        if not canonical_done and result.returncode == 0:
            raise SystemExit("DONE cut")
        return result

    monkeypatch.setattr(runtime, "push_refs", cut_push)
    monkeypatch.setattr(runtime, "git_commit", cut_commit)
    with pytest.raises(SystemExit, match="DONE cut"):
        run_test_iteration(engine)
    pending = state_payload(state)["delivery"]
    assert pending["product_settled_tip"] == report["workspace_head"]
    done = git(engine.control_worktree, "rev-parse", "HEAD").stdout.strip()
    git(working, "push", "origin", f"{report['code_base_head']}:refs/heads/main",
        f"--force-with-lease=refs/heads/main:{report['workspace_head']}")
    monkeypatch.setattr(
        runtime, "push_refs", lambda *_a, **_k: pytest.fail("republication"),
    )
    monkeypatch.setattr(
        runtime, "git_commit", lambda *_a, **_k: pytest.fail("second DONE"),
    )
    restarted = Devlegate(engine.env_file)
    if canonical_done:
        assert run_test_iteration(restarted) == 0
        assert state_payload(state).get("delivery") is None
        assert restarted._runtime_store.open_cycle("T-1") is None
        with sqlite3.connect(restarted._runtime_store.path) as connection:
            assert connection.execute(
                "SELECT completed, done_commit FROM delivery",
            ).fetchone() == (1, done)
    else:
        with pytest.raises(DevlegateError, match="rewritten or rewound"):
            run_test_iteration(restarted)
        assert state_payload(state)["delivery"] == {**pending, "done_commit": done}
        assert restarted._runtime_store.open_cycle("T-1") is not None
    assert counts == {"product": 1, "done": int(canonical_done), "commit": 1}
    assert binding.manager.path.is_dir()
    if dirty:
        assert wip.read_text() == "retain after contradiction\n"
    assert git(working, "rev-parse", "HEAD").stdout.strip() == report["workspace_head"]
