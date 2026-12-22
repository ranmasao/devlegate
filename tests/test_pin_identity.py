# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Real ref/remote effects with durable owner cuts, not manufactured receipts."""

import dataclasses
import sqlite3
import subprocess

import pytest
from resource_helpers import commit_resource_plan
from test_resource_binding import resources as resources

from devlegate.abandonment_evidence import EvidenceError
from devlegate.abandonment_refs import create_pin, publish_pin, require_pin
from devlegate.execution_workspace import ExecutionWorkspaceError
from devlegate.git import GitObservationError, run_git
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime_store import RuntimeStoreError, SQLiteRuntimeStore


def identity(binding):
    return {"location": "local", "head": binding.intent["base"],
            "ref": f"refs/devlegate/executions/{binding.manager.ticket_id}/"
                   f"{binding.intent['execution_id']}"}


def native(binding, ref):
    with binding.store(binding.manager).pin_facts(read_only=True) as facts:
        return facts.read(ref)


@pytest.mark.parametrize("remote", [False, True])
@pytest.mark.parametrize("cut", ["before-effect", "returned-effect", "before-commit",
                                  "lost-ack"])
def test_observe_first_reopen_never_repeats_a_proved_effect(
    resources, monkeypatch, remote, cut,
):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    if remote:
        create_pin(binding, pin["ref"], pin["head"])
    effect = "push" if remote else "update-ref"
    operation = publish_pin if remote else create_pin
    runner = binding.manager._runner
    commits = SQLiteRuntimeStore._commit
    mutations = []

    def observe(repo, *args, **kwargs):
        if args[0] == effect:
            mutations.append(args)
            if cut == "before-effect":
                raise RuntimeError("interrupted")
        result = runner(repo, *args, **kwargs)
        if args[0] == effect and cut == "returned-effect":
            raise RuntimeError("interrupted")
        return result

    def commit(store, connection):
        row = connection.execute(
            "SELECT local_created, remote_stage FROM preservation_pin WHERE ref = ?",
            (pin["ref"],),
        ).fetchone()
        settlement = row is not None and (row[1] == 2 if remote else row[0] == 1)
        if settlement and cut == "before-commit":
            raise RuntimeError("interrupted")
        commits(store, connection)
        if settlement and cut == "lost-ack":
            raise RuntimeError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(binding.manager, "_runner", observe)
        patch.setattr(SQLiteRuntimeStore, "_commit", commit)
        with pytest.raises(RuntimeError, match="interrupted"):
            operation(binding, pin["ref"], pin["head"])
    restarted = ResourceBinding.for_execution(
        binding.manager, binding.intent["execution_id"],
    )
    replay_mutations = []

    def replay(repo, *args, **kwargs):
        if args[0] == effect:
            replay_mutations.append(args)
        return runner(repo, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(restarted.manager, "_runner", replay)
        operation(restarted, pin["ref"], pin["head"])
    assert len(mutations) == 1
    assert len(replay_mutations) == (1 if cut == "before-effect" else 0)
    fact = require_pin(restarted, {**pin, "location": "remote" if remote else "local"})
    assert fact.local_created and fact.remote_stage == (2 if remote else 0)
    assert run_git(
        binding.manager.repo, "cat-file", "-t", pin["head"],
    ).stdout == "commit\n"
    assert not (binding.manager.root / "bindings").exists()


@pytest.mark.parametrize("occupant", ["same", "symbolic", "dangling", "moved"])
def test_preintent_occupant_is_never_adopted(resources, occupant):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    repo = binding.manager.repo
    if occupant in {"symbolic", "dangling"}:
        run_git(repo, "symbolic-ref", pin["ref"],
                "refs/heads/main" if occupant == "symbolic" else "refs/heads/missing")
    else:
        head = pin["head"]
        if occupant == "moved":
            (repo / "foreign").write_text("foreign\n")
            run_git(repo, "add", "foreign")
            run_git(repo, "commit", "-m", "foreign")
            head = run_git(repo, "rev-parse", "HEAD").stdout.strip()
        run_git(repo, "update-ref", pin["ref"], head)
    with pytest.raises(EvidenceError):
        create_pin(binding, pin["ref"], pin["head"])
    assert native(binding, pin["ref"]) is None


@pytest.mark.parametrize("change", ["missing", "moved", "symbolic", "unobservable"])
def test_settled_pin_is_not_current_git_proof(resources, monkeypatch, change):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    create_pin(binding, pin["ref"], pin["head"])
    before = native(binding, pin["ref"])
    repo = binding.manager.repo
    if change == "missing":
        run_git(repo, "update-ref", "-d", pin["ref"])
    elif change == "symbolic":
        run_git(repo, "symbolic-ref", pin["ref"], "refs/heads/main")
    elif change == "moved":
        (repo / "changed").write_text("changed\n")
        run_git(repo, "add", "changed")
        run_git(repo, "commit", "-m", "changed")
        run_git(repo, "update-ref", pin["ref"], "HEAD")
    else:
        runner = binding.manager._runner

        def unavailable(repo, *args, **kwargs):
            if args[0] == "symbolic-ref":
                raise OSError("observation unavailable")
            return runner(repo, *args, **kwargs)

        monkeypatch.setattr(binding.manager, "_runner", unavailable)
    with pytest.raises((EvidenceError, OSError)):
        require_pin(binding, pin)
    with pytest.raises((EvidenceError, OSError)):
        create_pin(binding, pin["ref"], pin["head"])
    assert native(binding, pin["ref"]) == before


def test_exact_subject_endpoint_conflict_and_sql_transitions(resources):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    create_pin(binding, pin["ref"], pin["head"])
    store = binding.store(binding.manager)
    before = native(binding, pin["ref"])
    with store.pin_facts(read_only=True) as facts:
        assert facts.connection.execute(
            "SELECT ref, execution, installation, head, local_created, remote_stage "
            "FROM preservation_pin",
        ).fetchall() == [(pin["ref"], binding.intent["execution_id"], None,
                         pin["head"], 1, 0)]
        assert facts.connection.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(EvidenceError, match="intent"):
        create_pin(binding, pin["ref"], "1" * 40)
    with store.pin_facts() as facts:
        state, revision = store.observe()
        store.replace(state, expected_revision=revision)
        with pytest.raises(ValueError, match="permission"):
            facts.authorize(
                binding.intent["execution_id"], binding.intent["generation"],
            )
    for sql in (
        "UPDATE preservation_pin SET head = '" + "1" * 40 + "'",
        "UPDATE preservation_pin SET remote_stage = 2",
        "UPDATE preservation_pin SET local_created = 0",
        "DELETE FROM preservation_pin",
        "INSERT OR REPLACE INTO preservation_pin "
        "SELECT ref, execution, installation, head, 0, 0 FROM preservation_pin",
    ):
        with pytest.raises(RuntimeStoreError):
            with store.pin_facts() as facts:
                facts.connection.execute(sql)
    assert native(binding, pin["ref"]) == before
    for field in ("generation", "cycle_id", "execution_id"):
        intent = {**binding.intent, field: "f" * 64}
        with pytest.raises((ExecutionWorkspaceError, EvidenceError)):
            forged = ResourceBinding(binding.manager, intent)
            create_pin(forged, pin["ref"], pin["head"])
    run_git(binding.manager.repo, "remote", "set-url", "origin", "/missing-endpoint")
    with pytest.raises(ExecutionWorkspaceError, match="endpoint"):
        publish_pin(binding, pin["ref"], pin["head"])
    assert native(binding, pin["ref"]) == before


def test_intent_rollback_and_lost_intent_ack(resources, monkeypatch):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    commits = SQLiteRuntimeStore._commit
    for committed in (False, True):
        def interrupted(store, connection):
            if committed:
                commits(store, connection)
            raise sqlite3.OperationalError("intent acknowledgement lost")

        with monkeypatch.context() as patch:
            patch.setattr(SQLiteRuntimeStore, "_commit", interrupted)
            with pytest.raises(EvidenceError, match="acknowledgement lost"):
                create_pin(binding, pin["ref"], pin["head"])
        assert (native(binding, pin["ref"]) is not None) == committed
        assert not run_git(binding.manager.repo, "show-ref", "--verify", pin["ref"],
                           check=False).stdout
    create_pin(binding, pin["ref"], pin["head"])
    assert dataclasses.asdict(native(binding, pin["ref"]))["local_created"]


@pytest.mark.parametrize("change", ["unowned-same", "missing", "lease", "unobservable"])
def test_remote_observation_and_absence_lease_are_independent(
    resources, monkeypatch, change,
):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    repo = binding.manager.repo
    create_pin(binding, pin["ref"], pin["head"])
    runner, pushes = binding.manager._runner, []
    if change == "unowned-same":
        run_git(repo, "push", "origin", f"{pin['head']}:{pin['ref']}")
    elif change == "missing":
        publish_pin(binding, pin["ref"], pin["head"])
        run_git(repo, "push", "origin", f":{pin['ref']}")
    elif change == "lease":
        (repo / "foreign").write_text("foreign\n")
        run_git(repo, "add", "foreign")
        run_git(repo, "commit", "-m", "foreign")

    def observe(repo, *args, **kwargs):
        if args[0] == "push":
            pushes.append(args)
            if change == "lease":
                run_git(repo, "push", "origin", f"HEAD:{pin['ref']}")
        if args[0] == "ls-remote" and change == "unobservable":
            raise OSError("remote unavailable")
        return runner(repo, *args, **kwargs)

    monkeypatch.setattr(binding.manager, "_runner", observe)
    with pytest.raises((EvidenceError, GitObservationError, OSError)):
        publish_pin(binding, pin["ref"], pin["head"])
    assert len(pushes) == (1 if change == "lease" else 0)
    if pushes:
        assert f"--force-with-lease={pin['ref']}:" in pushes[0]
    assert native(binding, pin["ref"]).remote_stage == {
        "unowned-same": 0, "missing": 2, "lease": 1, "unobservable": 0,
    }[change]
    assert require_pin(binding, pin).local_created


def test_historical_read_never_grants_new_pin_permission(resources):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    create_pin(binding, pin["ref"], pin["head"])
    successor = ResourceBinding.plan(
        binding.manager, execution_id="successor", base=binding.intent["base"],
        control=binding.intent["control"], ticket_blob=binding.intent["ticket_blob"],
        remote="origin",
    )
    commit_resource_plan(successor)
    assert require_pin(binding, pin).local_created
    with pytest.raises(EvidenceError, match="permission"):
        create_pin(binding, pin["ref"], pin["head"])
    assert native(binding, pin["ref"]).local_created


@pytest.mark.parametrize("remote", [False, True])
def test_return_status_cannot_override_exact_native_effect(
    resources, monkeypatch, remote,
):
    binding = resources
    binding.prepare()
    pin = identity(binding)
    if remote:
        create_pin(binding, pin["ref"], pin["head"])
    runner, effects = binding.manager._runner, []

    def lost_status(repo, *args, **kwargs):
        result = runner(repo, *args, **kwargs)
        if args[0] == ("push" if remote else "update-ref"):
            effects.append(args)
            return subprocess.CompletedProcess(
                result.args, 1, result.stdout, "lost status",
            )
        return result

    monkeypatch.setattr(binding.manager, "_runner", lost_status)
    operation = publish_pin if remote else create_pin
    operation(binding, pin["ref"], pin["head"])
    operation(binding, pin["ref"], pin["head"])
    assert len(effects) == 1
    assert native(binding, pin["ref"]).remote_stage == (2 if remote else 0)
