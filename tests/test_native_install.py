# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import service_harness
from service_harness import LiveService

from devlegate.launcher import LaunchCommand
from devlegate.project_registry import ProjectTarget
from devlegate.runtime import ExecutionPlan, GitObservation, StatusSnapshot
from devlegate.runtime_locator import RuntimeLocator
from devlegate.systemd_supervisor import SystemdSupervisor, render_unit, unit_path
from tools import build_distribution as graph
from tools import native_install as update


def stopped_status(blocked=False):
    observation = GitObservation(
        "main", False, "a" * 40, "origin/main", "a" * 40, True, "",
    )
    snapshot = StatusSnapshot(
        "idle", None, False, observation, observation, (), (), (), (), (), None,
        ExecutionPlan("blocked" if blocked else "none", "retained WIP"),
    )
    value = snapshot.as_dict()
    value.update(client={"version": "0.5.8"}, service={"state": "stopped"})
    value["execution"]["state"] = "idle"
    return json.dumps(value)


def write_payload(root, kind, content):
    binary = root / update.LAYOUT.executable
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_bytes(b"\x7fELF" + content)
    binary.chmod(0o755)
    marker = root / update.LAYOUT.provenance
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(
        json.dumps(
            {
                "package": "devlegate",
                "distribution": "debian" if kind == "deb" else "arch",
                "payload_sha256": update.digest(binary),
            }
        )
    )
    marker.chmod(0o644)
    return binary


@pytest.fixture
def host(tmp_path, monkeypatch):
    root = tmp_path / "host"
    proc = tmp_path / "proc"
    proc.mkdir()
    state = SimpleNamespace(
        root=root,
        proc=proc,
        events=[],
        projects={},
        issued=set(),
        stopped=set(),
        clients={},
        kind="deb",
        owners={"deb": "devlegate:amd64"},
        invalid=False,
        external=set(),
        build_error=None,
        build_result=0,
        corrupt_build=False,
        install_effect="updated",
        restart_errors=set(),
        on_install=None,
        on_poll=None,
        reader_blocked=False,
    )
    observe_service = update.observe
    state.actual_inventory = update.inventory
    state.actual_fleet_preflight = update.fleet_preflight
    monkeypatch.setattr(update, "ROOT", root)
    monkeypatch.setattr(update, "PROC", proc)
    monkeypatch.setattr(update, "_tool_exists", lambda _tool: True)
    monkeypatch.setattr(update.os, "getuid", lambda: 1234)
    monkeypatch.setattr(update.os, "geteuid", lambda: 1234)
    monkeypatch.setattr(update, "require_tools", lambda _tools: None)
    monkeypatch.setattr(update, "validate_builder_python", lambda _python: None)
    # Advance the mocked drain on poll intervals, independent of host I/O time.
    now = 0.0

    def advance(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(update, "DRAIN_TIMEOUT", 0.25)
    monkeypatch.setattr(
        update, "time", SimpleNamespace(monotonic=lambda: now, sleep=advance),
    )

    def query(tool, *argv):
        kind = "deb" if tool == "dpkg-query" else "arch"
        owner = state.owners.get(kind)
        if argv[0] in {"--search", "-Qoq"}:
            if owner is None:
                msg = (
                    "no path found matching pattern"
                    if kind == "deb"
                    else "No package owns"
                )
                return subprocess.CompletedProcess(argv, 1, "", msg)
            suffix = f": {argv[-1]}" if kind == "deb" else ""
            return subprocess.CompletedProcess(argv, 0, f"{owner}{suffix}\n", "")
        if kind == "deb":
            status = "unpacked" if state.invalid else "installed"
            line = f"install ok {status}\tamd64\t0.5.8\n"
        else:
            line = f"{owner} 0.5.8-1\n"
        return subprocess.CompletedProcess(argv, 0, line, "")

    def add(alias, mode=None):
        repo = tmp_path / alias
        repo.mkdir()
        locator = RuntimeLocator(repo, tmp_path / "state", alias)
        update.SQLiteRuntimeStore(locator.state_dir, locator.state_key).probe()
        target = ProjectTarget(alias, repo / ".env", repo, locator)
        pid = 100 + len(state.projects)
        process = (
            None
            if mode is None
            else update.ProcessHost(
                update.ProcessIdentity(pid, "123", 1234),
                mode,
                str(target.env_file),
            )
        )
        unit = (
            update.Unit("devlegate-one.service", "unit-hash", pid, False)
            if (mode == "external")
            else None
        )
        state.projects[alias] = update.Service(
            target,
            unit,
            process,
            f"old-{alias}" if process else None,
        )
        return state.projects[alias]

    def observe(target, _binary):
        service = state.projects[target.alias]
        if target.alias in state.stopped & state.issued:
            unit = replace(service.unit, pid=0, idle=True) if service.unit else None
            return update.Service(target, unit)
        return service

    state.observe_fixture = observe

    def projects(binary):
        return {
            key: update.observe(service.target, binary)
            for key, service in state.projects.items()
        }

    class Client:
        code = 0

        def poll(self):
            if state.on_poll:
                state.on_poll()
            return self.code

    def request_stop(service, binary, diagnostics):
        assert binary == root / update.LAYOUT.executable
        diagnostics.write_text(f"stop {service.alias}\n")
        state.events.append(("stop", service.target.alias))
        state.issued.add(service.target.alias)
        client = Client()
        state.clients[service.target.alias] = client
        return client

    def proof(service, _binary):
        key = service.target.alias
        state.events.append(("proof", key))
        if key in state.issued & state.stopped:
            return f"completed-{key}"
        return None

    def build(args, *, expected_source, native_result):
        assert expected_source.commit == state.project.commit
        assert state.issued == {
            key for key, value in state.projects.items() if value.host
        }
        assert not any(
            event[0] == "proof" for event in state.events[state.invocation_start:]
        )
        state.events.append(("build", args.target))
        (args.output_dir / f"devlegate-{args.target}-build.log").write_text(
            "build diagnostics",
        )
        (args.output_dir / f"devlegate-{args.target}-standalone-build.json").write_text(
            json.dumps({"source_commit": expected_source.commit}),
        )
        state.artifact = args.output_dir / f"exact.{args.target}"
        state.artifact.write_bytes(b"validated package")
        if state.build_error:
            raise state.build_error
        binary = write_payload(tmp_path / "validated", state.kind, b"new payload")
        native_result(state.artifact, binary)
        if state.corrupt_build:
            state.artifact.write_bytes(b"corrupt after validation")
        return state.build_result

    def run(command, **kwargs):
        if command[0] == sys.executable:
            return subprocess.CompletedProcess(command, 0)
        if command[-2:] == ["status", "--json"]:
            state.events.append(("reader", command[2]))
            return subprocess.CompletedProcess(
                command, int(state.reader_blocked),
                stopped_status(state.reader_blocked),
            )
        state.events.append(("install", command))
        assert set(state.issued) <= state.stopped
        assert command[-1] == str(state.artifact)
        assert command[1:4] == (
            ["--", "/usr/bin/dpkg", "--install"]
            if state.kind == "deb"
            else ["--", "/usr/bin/pacman", "-U"]
        )
        if state.on_install:
            state.on_install()
        if state.install_effect == "partial":
            state.invalid = True
            (root / update.LAYOUT.executable).write_bytes(b"\x7fELFpartial")
        if state.install_effect == "updated":
            write_payload(root, state.kind, b"new payload")
        return subprocess.CompletedProcess(
            command, int(state.install_effect not in {"updated", "unchanged-success"})
        )

    def restart(service, binary):
        state.events.append(("restart", service.target.alias, service.mode))
        assert binary == root / update.LAYOUT.executable
        if service.target.alias in state.restart_errors:
            raise update.UpdateError("readiness not confirmed")

    monkeypatch.setattr(update, "_run_query", query)
    monkeypatch.setattr(update, "exceptions", lambda *_args: set(state.external))
    monkeypatch.setattr(update, "inventory", projects)
    def fleet(binary, _leave_offline=()):
        services = update.inventory(binary)
        return update.FleetPlan([
            update.ProjectPlan(
                alias, str(s.target.repo), str(update.SQLiteRuntimeStore(
                    s.target.locator.state_dir, s.target.locator.state_key,
                ).path), update.compatibility(s.target), "fixture current reader",
                "operational observation", "fixture", "fixture",
                "stop-and-restore" if s.restorable else "remain-stopped",
                "retain exact proofs", s,
            ) for alias, s in services.items()
        ], [], {alias: str(s.target.env_file) for alias, s in services.items()})
    monkeypatch.setattr(update, "fleet_preflight", fleet)
    monkeypatch.setattr(update, "observe", observe)
    monkeypatch.setattr(update, "stop", request_stop)
    monkeypatch.setattr(update, "stop_proof", proof)
    monkeypatch.setattr(update, "restart", restart)
    monkeypatch.setattr(update.subprocess, "run", run)
    monkeypatch.setattr(
        update,
        "ProjectRegistry",
        lambda **_kwargs: SimpleNamespace(
            target_for_alias=lambda alias: state.projects[alias].target,
            projects=lambda: {
                alias: str(service.target.env_file)
                for alias, service in state.projects.items()
            },
        ),
    )
    state.add = add
    state.observe_service = observe_service
    state.project = graph.Source(tmp_path, "a" * 40, "0.5.8", sys.executable)
    state.output = tmp_path / "out"

    def invoke(*, preflight=lambda _args: state.project, extra=()):
        state.invocation_start = len(state.events)
        args = graph.parser().parse_args(
            ["native-install", "--output-dir", str(state.output), *extra]
        )
        return update.native_install(args, preflight=preflight, build=build)

    state.invoke = invoke
    return state


def journal(host):
    (path,) = host.output.glob("*/restart-inventory.jsonl")
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_human_install_route_preserves_plan_and_restart_inventory(
    host, capsys,
):
    write_payload(host.root, "deb", b"old payload")
    host.add("prepared-one")
    host.add("prepared-two")
    host.add("running", "internal")
    host.stopped.add("running")
    plan = update.fleet_preflight(host.root / update.LAYOUT.executable)
    plan.display(structured=True)
    expected = json.loads(capsys.readouterr().out)
    # Keep the host fixture's disposable builder and installer via its normal
    # invoke route; exercise the real parser and complete installer effects.
    assert host.invoke() == 0
    output = capsys.readouterr().out
    assert output.startswith("Restart inventory and diagnostics: ")
    assert "Native-install fleet preflight" not in output
    assert "Preflight admitted." not in output
    assert not any(f"@{alias} details" in output for alias in host.projects)
    assert '"compatibility"' not in output and "{'" not in output
    records = journal(host)
    assert records[0]["projects"] == expected["projects"]
    assert [event for event in host.events if event[0] == "restart"] == [
        ("restart", "running", "internal"),
    ]


def test_json_without_plan_refuses_before_inventory(host, monkeypatch):
    def forbidden(*_args):
        pytest.fail("format error reached operational observations")

    monkeypatch.setattr(update, "installed", forbidden)
    with pytest.raises(update.UpdateError, match="--json requires --plan"):
        host.invoke(extra=["--json"])
    assert host.events == []
    assert not host.output.exists()


@pytest.mark.parametrize("kind", ["deb", "arch"])
@pytest.mark.parametrize("blocked", [False, True])
def test_same_version_reinstall_uses_database_owner_and_exact_artifact(
    host, kind, blocked,
):
    host.reader_blocked = blocked
    host.kind = kind
    host.owners = {kind: "devlegate"}
    write_payload(host.root, kind, b"old payload")
    assert host.invoke() == 0
    assert [event[0] for event in host.events] == ["build", "install"]
    assert host.events[0] == ("build", kind)
    first, last = journal(host)[0], journal(host)[-1]
    assert first["installed"]["version"] == last["installed"]["version"]
    assert first["installed"]["sha256"] != last["installed"]["sha256"]


def retained_packages(host):
    return sorted((host.output / "native-builds").glob("*/*/*"))


@pytest.mark.parametrize("kind", ["deb", "arch"])
@pytest.mark.parametrize("active", [False, True])
def test_repeated_rebuild_repairs_artifact_and_runtime_without_duplicate_packages(
    host, kind, active,
):
    host.kind = kind
    host.owners = {kind: "devlegate"}
    write_payload(host.root, kind, b"old payload")
    host.add("stopped")
    if active:
        host.add("running", "internal")
        host.stopped.add("running")
    assert host.invoke() == 0
    (retained,) = retained_packages(host)
    retained.write_bytes(b"damaged artifact")
    # A self-consistent installed payload can still need deliberate repair.
    write_payload(host.root, kind, b"damaged runtime")
    host.issued.clear()
    assert host.invoke() == 0
    assert retained_packages(host) == [retained]
    assert retained.read_bytes() == b"validated package"
    assert (host.root / update.LAYOUT.executable).read_bytes() == b"\x7fELFnew payload"
    assert [event[0] for event in host.events].count("build") == 2
    assert [event[0] for event in host.events].count("install") == 2
    assert [event[0] for event in host.events].count("restart") == (2 if active else 0)
    journals = sorted(host.output.glob("native-install-*/restart-inventory.jsonl"))
    assert len(journals) == 2
    for path in journals:
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        published = next(row for row in rows if row["event"] == "published")
        assert published["path"] == str(retained)
        assert "installed-verified" in {row["event"] for row in rows}
        log = path.parent / f"devlegate-{kind}-build.log"
        assert log.read_text() == "build diagnostics"
        report = path.parent / f"devlegate-{kind}-standalone-build.json"
        assert json.loads(report.read_text()) == {"source_commit": host.project.commit}
        stops = [row for row in rows if row["event"] == "stop-attempt"]
        assert len(stops) == int(active)
        for row in stops:
            assert row["project"] == "@running"
            diagnostics = Path(row["diagnostics"])
            assert diagnostics.parent == path.parent
            assert diagnostics.read_text() == "stop @running\n"
        assert not list(path.parent.glob(".build-*"))
        assert not any(p.suffix in {".deb", ".arch"} for p in path.parent.rglob("*"))


def test_destinations_distinguish_exact_revision_target_and_output_root(host):
    write_payload(host.root, "deb", b"old payload")
    assert host.invoke() == 0
    (first,) = retained_packages(host)
    host.project = replace(host.project, commit="a" * 39 + "b")
    assert host.invoke() == 0
    assert len(retained_packages(host)) == 2
    assert first.read_bytes() == b"validated package"
    host.kind = "arch"
    host.owners = {"arch": "devlegate"}
    write_payload(host.root, "arch", b"old payload")
    assert host.invoke() == 0
    assert len(retained_packages(host)) == 3
    old_output = host.output
    host.output = host.output.parent / "chosen-output"
    assert host.invoke() == 0
    (chosen,) = retained_packages(host)
    assert chosen.relative_to(host.output).parts == (
        "native-builds", host.project.commit, "arch-x86_64", "exact.arch",
    )
    assert len(list(old_output.glob("native-builds/*/*/*"))) == 3


@pytest.mark.parametrize("kind", ["deb", "arch"])
@pytest.mark.parametrize("failure", ["exception", "nonzero", "changed", "publication"])
def test_failed_rebuild_preserves_previous_artifact_and_restores_services(
    host, kind, failure, monkeypatch,
):
    host.kind = kind
    host.owners = {kind: "devlegate"}
    write_payload(host.root, kind, b"old payload")
    host.add("running", "internal")
    host.stopped.add("running")
    assert host.invoke() == 0
    (retained,) = retained_packages(host)
    original = retained.read_bytes()
    host.issued.clear()
    if failure == "exception":
        host.build_error = RuntimeError("failed build")
    elif failure == "nonzero":
        host.build_result = 1
    elif failure == "changed":
        host.corrupt_build = True
    else:
        replace_file = os.replace

        def fail_publication(src, dst):
            if dst == retained:
                raise OSError("publication failed")
            return replace_file(src, dst)

        monkeypatch.setattr(update.os, "replace", fail_publication)
    assert host.invoke() == 1
    assert retained_packages(host) == [retained]
    assert retained.read_bytes() == original
    assert [event[0] for event in host.events].count("install") == 1
    assert host.events[-1] == ("restart", "running", "internal")
    assert not list(host.output.glob("native-install-*/.build-*"))
    assert not list(host.output.glob("native-builds/*/*/.pending-*"))


def test_install_exit_zero_cannot_substitute_for_payload_verification(host):
    write_payload(host.root, "deb", b"old payload")
    host.add("one", "internal")
    host.stopped.add("one")
    host.install_effect = "unchanged-success"
    assert host.invoke() == 1
    assert host.events[-1] == ("restart", "one", "internal")
    assert "observed-package" in {row["event"] for row in journal(host)}


@pytest.mark.parametrize("old_running", [False, True])
def test_native_cross_schema_opt_in_refuses_before_other_owner_stop(
    host, monkeypatch, capsys, old_running,
):
    monkeypatch.setenv("COLUMNS", "45")
    write_payload(host.root, "deb", b"old payload")
    host.add("prepared", "internal")
    old = host.add("old", "internal" if old_running else None)
    absent = host.add("absent")
    old_path = update.SQLiteRuntimeStore(
        old.target.locator.state_dir, old.target.locator.state_key,
    ).path
    absent_path = update.SQLiteRuntimeStore(
        absent.target.locator.state_dir, absent.target.locator.state_key,
    ).path
    with sqlite3.connect(old_path) as db:
        db.execute("PRAGMA user_version=20")
    absent_path.unlink()
    before = old_path.read_bytes()
    monkeypatch.setattr(update, "inventory", host.actual_inventory)
    monkeypatch.setattr(update, "fleet_preflight", host.actual_fleet_preflight)
    monkeypatch.setattr(update, "manager_candidate", lambda *_: "unproven manager")
    monkeypatch.setattr(
        update, "authority_present",
        lambda target: target.alias == "old" and old_running,
    )
    with pytest.raises(update.UpdateError, match="^fleet preflight refused$"):
        host.invoke(extra=["--leave-offline", "old"])
    assert host.events == []
    assert old_path.read_bytes() == before
    assert not absent_path.exists()
    output = capsys.readouterr().out
    assert "@prepared" not in output
    assert "@old" in output and "@absent" in output
    assert "cannot prove offline eligibility" in " ".join(output.split())
    # Blocker prose may wrap; retain its complete diagnostic and attribution.
    assert (
        "@absent [uninitialized retirement admission]: "
        "absent database is not retirement proof;"
    ) in " ".join(output.split())
    assert not host.output.exists()


@pytest.mark.parametrize("change", ["schema", "stopped-unit", "registry"])
def test_real_fleet_rechecks_disposition_and_identity_before_replacement(
    host, monkeypatch, change,
):
    write_payload(host.root, "deb", b"old payload")
    host.add("running", "internal")
    stopped = host.add("stopped")
    host.stopped.add("running")
    monkeypatch.setattr(update, "inventory", host.actual_inventory)
    monkeypatch.setattr(update, "fleet_preflight", host.actual_fleet_preflight)
    monkeypatch.setattr(update, "manager_candidate", lambda *_: "unproven manager")

    def mutate():
        if change == "schema":
            path = update.SQLiteRuntimeStore(
                stopped.target.locator.state_dir, stopped.target.locator.state_key,
            ).path
            with sqlite3.connect(path) as db:
                db.execute("PRAGMA user_version=20")
        elif change == "stopped-unit":
            host.projects["stopped"] = replace(
                stopped, unit=update.Unit("changed.service", "different", 0, True),
            )
        else:
            host.projects.pop("stopped", None)

    host.on_poll = mutate
    assert host.invoke() == 1
    assert not any(event[0] == "install" for event in host.events)
    assert [event[1] for event in host.events if event[0] == "restart"] == ["running"]


@pytest.mark.parametrize(
    "change", ["schema", "reader-error", "reader-running", "package", "registry"],
)
def test_restore_never_starts_with_mismatched_state_reader_or_package(
    host, monkeypatch, change,
):
    write_payload(host.root, "deb", b"old payload")
    service = host.add("running", "internal")
    host.stopped.add("running")
    run = update.subprocess.run

    def changed(command, **kwargs):
        result = run(command, **kwargs)
        if command[-2:] == ["status", "--json"]:
            if change == "reader-error":
                return subprocess.CompletedProcess(command, 1, "")
            if change == "reader-running":
                return subprocess.CompletedProcess(
                    command, 0, '{"service":{"state":"running"}}',
                )
            if change == "schema":
                path = update.SQLiteRuntimeStore(
                    service.target.locator.state_dir,
                    service.target.locator.state_key,
                ).path
                with sqlite3.connect(path) as db:
                    db.execute("PRAGMA user_version=20")
            elif change == "package":
                write_payload(host.root, "deb", b"changed after reader")
            else:
                host.projects["running"] = replace(
                    service, target=replace(service.target, repo=host.root),
                )
        return result

    monkeypatch.setattr(update.subprocess, "run", changed)
    assert host.invoke() == 1
    assert any(event[0] == "install" for event in host.events)
    assert not any(event[0] == "restart" for event in host.events)


@pytest.mark.parametrize(
    "owners",
    [
        {},
        {"arch": "standalone"},
        {"deb": "devlegate", "arch": "devlegate"},
        {"deb": "devlegate, unrelated"},
    ],
)
def test_refuses_unowned_unsupported_or_ambiguous_executable(host, owners):
    write_payload(host.root, "deb", b"old payload")
    host.owners = owners
    host.add("one", "internal")
    with pytest.raises(update.UpdateError, match="one supported native owner"):
        host.invoke()
    assert host.events == []


@pytest.mark.parametrize(
    "reason",
    ["missing executable", "venv", "source", "installer", "uncertain owner", "ticket"],
)
def test_preflight_refusals_are_effect_free(host, monkeypatch, reason):
    host.add("one", "external")
    options = {}

    def refuse(_arg):
        raise update.UpdateError("uncertain preflight")

    if reason != "missing executable":
        binary = write_payload(host.root, "deb", b"old payload")
        if reason == "venv":
            binary.write_text("#!/venv/bin/python\n")
        elif reason == "source":
            options["preflight"] = refuse
        elif reason == "installer":
            monkeypatch.setattr(update, "_tool_exists", lambda tool: tool != "sudo")
        elif reason == "uncertain owner":
            monkeypatch.setattr(update, "inventory", refuse)
        elif reason == "ticket":
            options["extra"] = ["--ticket", "T-1"]
    with pytest.raises(update.UpdateError):
        host.invoke(**options)
    assert host.events == []


def cached_services(host, binary, monkeypatch):
    """Use production host selection with simulated workflow observations."""
    monkeypatch.setattr(update, "observe", host.observe_service)
    bootstrap = host.proc.parent / "unzipped_pexes" / "hash"
    bootstrap.mkdir(parents=True)
    envs = {}
    for service in host.projects.values():
        envs[service.target.env_file] = service.target
        if service.host is None:
            continue
        mode = service.host.mode
        env = [f"SCIE={binary}"]
        if mode in {"external", "internal"}:
            env.append(f"DEVLEGATE_HOST_MODE={mode}")
        if mode == "external":
            env.append("DEVLEGATE_REQUIRE_NOTIFY=1")
        command = "once" if mode == "once" else "foreground"
        proc_process(
            host.proc,
            service.host.identity.pid,
            ["/cache/nce/cpython/bin/python3.12", bootstrap,
             "--env", service.target.env_file, command],
            env,
        )

    def health(target):
        service = host.observe_fixture(target, binary)
        if service.host is None:
            return None
        return {
            "pid": service.host.identity.pid, "instance_id": service.instance,
            "ready": True, "lifecycle": {"intent": "none"},
        }

    monkeypatch.setattr(update, "observed_health", health)
    monkeypatch.setattr(
        update, "authority_present", lambda target: health(target) is not None,
    )

    def unit(target, _binary):
        return host.observe_fixture(target, binary).unit

    monkeypatch.setattr(update, "observe_unit", unit)
    real_identity = update.process_identity

    def identity(path):
        info = real_identity(path)
        return replace(info, uid=1234) if info else None

    monkeypatch.setattr(update, "process_identity", identity)


def test_all_graceful_stops_overlap_build_and_wait_for_each_completion(
    host, capsys, monkeypatch,
):
    host.kind = "arch"
    host.owners = {"arch": "devlegate"}
    binary = write_payload(host.root, "arch", b"old payload")
    host.add("one", "external")
    host.add("two", "internal")
    host.add("stopped")
    cached_services(host, binary, monkeypatch)

    def progress():
        assert ("build", "arch") in host.events
        host.clients["one"].code = 1  # Lost acknowledgement; proof still required.
        host.stopped.add("one")
        if host.events.count(("proof", "two")) >= 2:
            host.stopped.add("two")

    host.on_poll = progress
    assert host.invoke() == 0
    assert host.events[:3] == [("stop", "one"), ("stop", "two"), ("build", "arch")]
    assert [event for event in host.events if event[0] == "restart"] == [
        ("restart", "one", "systemd"),
        ("restart", "two", "internal"),
    ]
    events = [row["event"] for row in journal(host)]
    assert events.index("install-attempt") > max(
        i for i, event in enumerate(events) if event == "stopped"
    )
    assert "stop client exited 1; graceful completion proved" in capsys.readouterr().out


@pytest.mark.parametrize("reason", ["wrong pid", "wrong user"])
def test_cached_systemd_identity_mismatch_is_effect_free(host, monkeypatch, reason):
    binary = write_payload(host.root, "deb", b"old payload")
    service = host.add("one", "external")
    cached_services(host, binary, monkeypatch)
    if reason == "wrong pid":
        host.projects["one"] = replace(service, unit=replace(service.unit, pid=999))
        message = "supervisor disagree"
    else:
        monkeypatch.setattr(update.os, "getuid", lambda: 2345)
        monkeypatch.setattr(update.os, "geteuid", lambda: 2345)
        message = "cannot be attributed to this user"
    with pytest.raises(update.UpdateError, match=message):
        host.invoke()
    assert host.events == []


@pytest.mark.parametrize(
    "failure",
    [
        "build",
        "stop",
        "changed",
        "old",
        "partial",
        "interrupted",
        "install-interrupted",
        "restart",
    ],
)
@pytest.mark.parametrize("blocked", [False, True])
def test_failure_recovers_only_known_stopped_persistent_owners(
    host, monkeypatch, failure, blocked,
):
    host.reader_blocked = blocked
    write_payload(host.root, "deb", b"old payload")
    host.add("one", "external")
    host.add("two", "internal")
    host.add("once", "once")
    host.add("foreground", "foreground")
    monkeypatch.setattr("builtins.input", lambda _prompt: "yes")
    host.stopped.update(("one", "once", "foreground"))
    if failure not in {"stop", "build", "interrupted"}:
        host.stopped.add("two")
    if failure == "build":
        host.build_error = update.UpdateError("failed validation")
    elif failure == "interrupted":
        host.build_error = KeyboardInterrupt()
    elif failure in {"old", "partial"}:
        host.install_effect = failure
    elif failure == "restart":
        host.restart_errors.add("one")
    elif failure == "changed":

        def changed(*_args):
            if host.issued:
                host.stopped.discard("two")
                host.projects["two"] = replace(host.projects["two"], instance="new")
            return set()

        monkeypatch.setattr(update, "exceptions", changed)
    elif failure == "install-interrupted":

        def interrupt():
            raise KeyboardInterrupt

        host.on_install = interrupt

    assert host.invoke() == (130 if "interrupted" in failure else 1)
    restarts = [event[1] for event in host.events if event[0] == "restart"]
    assert restarts == (
        []
        if failure in {"partial", "install-interrupted"}
        else ["one", "two"]
        if failure in {"old", "restart"}
        else ["one"]
    )
    assert any(event[0] == "install" for event in host.events) == (
        failure in {"old", "partial", "install-interrupted", "restart"}
    )
    assert journal(host)[0]["event"] == "preflight"
    if failure in {"partial", "install-interrupted"}:
        preserved = next(
            row for row in journal(host)
            if row["event"] == "build-output-preserved"
        )
        assert host.artifact.parent == Path(preserved["directory"])
        assert host.artifact.read_bytes() == b"validated package"
    else:
        assert not list(host.output.glob("native-install-*/.build-*"))


@pytest.mark.parametrize("response", ["no", "", None, "yes"])
def test_exceptions_require_affirmative_acknowledgement(
    host, capsys, monkeypatch, response
):
    write_payload(host.root, "deb", b"old payload")
    host.add("attached", "foreground")
    host.add("once", "once")
    cached_services(host, host.root / update.LAYOUT.executable, monkeypatch)
    host.stopped.update(("attached", "once"))
    exceptional = update.ProcessHost(
        update.ProcessIdentity(888, "1", 4567), "once", "/other"
    )
    host.external.add(exceptional)

    def answer(prompt):
        assert "Continue" in prompt
        assert not host.events
        if response is None:
            raise EOFError
        return response

    monkeypatch.setattr("builtins.input", answer)
    if response == "yes":
        assert host.invoke() == 0
        assert [event for event in host.events if event[0] == "stop"] == [
            ("stop", "attached"), ("stop", "once"),
        ]
        assert not any(event[0] == "restart" for event in host.events)
    else:
        with pytest.raises(update.UpdateError, match="did not acknowledge"):
            host.invoke()
        assert host.events == []
    output = capsys.readouterr().out
    assert "PID 888" in output and "old runtime" in output
    assert "cannot be restored automatically" in output and "foreground" in output


@pytest.mark.parametrize("answer", ["no", "yes"])
def test_changed_exception_requires_fresh_consent(host, monkeypatch, answer):
    write_payload(host.root, "deb", b"old payload")
    host.add("one", "internal")
    host.stopped.add("one")
    exceptional = update.ProcessHost(
        update.ProcessIdentity(888, "1", 4567), "once", "/other"
    )
    host.external.add(exceptional)
    prompts = []

    def respond(prompt):
        prompts.append(prompt)
        if len(prompts) == 1:
            host.external = {replace(exceptional, project="/changed")}
            return "yes"
        return answer

    monkeypatch.setattr("builtins.input", respond)
    assert host.invoke() == int(answer == "no")
    assert len(prompts) == 2
    assert any(event[0] == "install" for event in host.events) == (answer == "yes")
    assert host.events[-1] == ("restart", "one", "internal")


def proc_process(proc, pid, args, env=(), *, lock=False):
    path = proc / str(pid)
    path.mkdir()
    (path / "stat").write_text(f"{pid} (arbitrary title) S " + "0 " * 18 + "123")
    (path / "cmdline").write_bytes(b"\0".join(os.fsencode(arg) for arg in args))
    (path / "environ").write_bytes(b"\0".join(os.fsencode(arg) for arg in env))
    (path / "cwd").symlink_to("/sample-project")
    (path / "fd").mkdir()
    if lock:
        (path / "fd" / "3").symlink_to(f"/state/locks/{'f' * 64}.lock")
        (path / "fdinfo").mkdir()
        (path / "fdinfo" / "3").write_text("lock: 1: FLOCK  ADVISORY  WRITE ...")


def test_process_inventory_uses_package_process_identity(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(update, "PROC", tmp_path)
    binary = Path("/usr/bin/devlegate")

    def process(*args, **kwargs):
        proc_process(tmp_path, *args, **kwargs)

    process(11, [binary, "--env", "/registered/.env", "foreground"])
    process(12, [binary, "@other", "once"], lock=True)
    env = [f"SCIE={binary}", "DEVLEGATE_HOST_MODE=internal"]
    bootstrap = tmp_path / "unzipped_pexes" / "hash"
    bootstrap.mkdir(parents=True)
    cached = ["/cache/nce/cpython/bin/python3.12", bootstrap]
    process(
        13,
        [*cached, "--env", "/unregistered/.env", "foreground"],
        env,
        lock=True,
    )
    process(14, [binary, "status", "foreground"])
    process(15, ["/cache/python", "-c", "foreground"], env)
    process(16, ["/opt/other/devlegate", "foreground"])
    process(17, ["/cache/python", binary, "@restricted", "foreground"])
    process(18, ["unrelated"])
    process(19, [binary, "foreground"])
    process(20, [*cached, "@other", "status", "foreground"], env)
    process(21, [*cached, "_worker", "foreground"], env)
    process(22, [*cached, "@other", "foreground"], env)  # no runtime lock
    process(23, [*cached, "@other", "once"], ["SCIE=/opt/other/devlegate"], lock=True)
    real_items = update._items
    real_identity = update.process_identity

    def items(path):
        if (path.parent.name, path.name) in {("17", "environ"), ("18", "cmdline")}:
            raise PermissionError(path)
        return real_items(path)

    def identity(path):
        info = real_identity(path)
        return replace(info, uid=4567) if info and info.pid in {12, 17} else info

    monkeypatch.setattr(update, "_items", items)
    monkeypatch.setattr(update, "process_identity", identity)
    actual_lock = update._runtime_lock

    def restricted_lock(path):
        if path.name == "17":
            raise PermissionError(path)
        return actual_lock(path)

    monkeypatch.setattr(update, "_runtime_lock", restricted_lock)
    services = update.exceptions(binary, {identity(tmp_path / "11")})
    assert {(host.identity.pid, host.mode, host.project) for host in services} == {
        (12, "once", "@other"),
        (13, "internal", "/unregistered/.env"),
        (17, "foreground (supervision unverified)", "@restricted"),
    }
    for pid in (15, 20, 21, 23):
        info = identity(tmp_path / str(pid))
        assert update.process_host(info, binary, registered=True) is None
    assert capsys.readouterr().out == ""


def test_parser_native_install_is_explicit_and_refuses_ticket(monkeypatch, capsys):
    assert "native-install" in graph.parser().format_help()
    assert "native-install" not in graph.expand_targets("all")
    with pytest.raises(SystemExit) as help_exit:
        graph.parser().parse_args(["native-install", "--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    assert "--ticket is not accepted" in help_text
    assert "--ticket ID" not in help_text
    monkeypatch.setattr(
        sys, "argv", ["build_distribution.py", "--ticket", "T-1", "native-install"]
    )
    assert graph.main() == 1
    assert "native-install does not accept --ticket" in capsys.readouterr().err


@pytest.mark.parametrize("systemd", [False, True], ids=["attached", "systemd"])
def test_real_stop_receipt_requires_exit_and_released_authority(
    git_fixture,
    tmp_path,
    monkeypatch,
    systemd,
    capfd,
):
    binary = tmp_path / "native-launcher"
    # The stand-in outer launcher is only used by the stop client. The daemon
    # itself starts with the cached interpreter/directory argv shape.
    gate = tmp_path / "build-rendering"
    exit_code = 7 if systemd else 0
    binary.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, subprocess, sys, time\n"
        f"gate = pathlib.Path({str(gate)!r})\n"
        "stopping = sys.argv[-1] == 'stop'\n"
        "if stopping:\n"
        " while not gate.exists(): time.sleep(0.01)\n"
        " print('delayed stop stdout', flush=True)\n"
        " print('delayed stop stderr', file=sys.stderr, flush=True)\n"
        f"code = subprocess.call([{sys.executable!r}, "
        "'-m', 'devlegate', *sys.argv[1:]])\n"
        f"raise SystemExit((code or {exit_code}) if stopping else code)\n"
    )
    binary.chmod(0o755)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parents[1] / "src"))
    monkeypatch.delenv("PEX", raising=False)
    monkeypatch.setenv("SCIE", str(binary))
    cache = tmp_path / "cache"
    interpreter = cache / "nce" / "cpython" / "bin" / "python3.12"
    interpreter.parent.mkdir(parents=True)
    interpreter.symlink_to(sys.executable)
    pex = cache / "unzipped_pexes" / "hash"
    pex.mkdir(parents=True)
    bootstrap = Path(service_harness.__file__).with_name("service_bootstrap.py")
    (pex / "__main__.py").write_text(
        "import os, runpy, sys\n"
        "root = os.path.join(os.environ['XDG_CONFIG_HOME'], 'containment')\n"
        "sys.argv[1:1] = ['--containment-root', root, "
        "'--', sys.executable, '-m', 'devlegate']\n"
        f"runpy.run_path({str(bootstrap)!r}, run_name='__main__')\n"
    )

    monkeypatch.setattr(
        service_harness,
        "compose_test_service_command",
        lambda command, _: list(command),
    )
    config = git_fixture["config"]
    live = LiveService(
        git_fixture["working"], config,
        (str(interpreter), str(pex), "--env", str(config), "foreground"),
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(live.registry_home))
    if systemd:
        monkeypatch.setenv("DEVLEGATE_HOST_MODE", "external")
        monkeypatch.setenv("DEVLEGATE_REQUIRE_NOTIFY", "1")
        notify = f"@devlegate-native-test-{os.getpid()}"
        # A disposable datagram receiver stands in for the user manager's
        # notification socket. No unit is installed or host systemctl invoked.
        receiver = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        receiver.bind("\0" + notify[1:])
        monkeypatch.setenv("NOTIFY_SOCKET", notify)
        unit_dir = tmp_path / "units"
        unit_dir.mkdir()
        unit = unit_path(live.locator, unit_dir)
        launcher = LaunchCommand.executable(binary)
        unit.write_text(render_unit(live.locator, config, launcher=launcher))
        overrides = {}

        def run(command, **_kwargs):
            if command == ["systemctl", "--user", "show-environment"]:
                return subprocess.CompletedProcess(command, 0, "", "")
            assert command[:3] == ["systemctl", "--user", "show"]
            assert command[-1] == unit.name
            pid = live.process.pid if live.process.poll() is None else 0
            values = {
                "LoadState": "loaded", "ActiveState": "active" if pid else "inactive",
                "MainPID": str(pid), "Job": "0", "FragmentPath": str(unit),
                "DropInPaths": "", "NeedDaemonReload": "no",
                "ExecStart": f"{{ path={binary} ; argv[]={binary} ... }}",
                "KillMode": "mixed", "KillSignal": "15", "TimeoutStopUSec": "infinity",
                "Restart": "no", **overrides,
            }
            output = "\n".join(f"{key}={value}" for key, value in values.items())
            return subprocess.CompletedProcess(command, 0, output, "")

        def supervisor(**kwargs):
            return SystemdSupervisor(unit_directory=unit_dir, runner=run, **kwargs)

        monkeypatch.setattr(update, "SystemdSupervisor", supervisor)
    else:
        receiver = nullcontext()
    with receiver, live:
        proc = update.PROC / str(live.process.pid)
        assert update._items(proc / "cmdline") == list(live.command)
        env = update._items(proc / "environ")
        assert f"SCIE={binary}" in env
        assert not any(item.startswith("PEX=") for item in env)
        if systemd:
            for key, value, message in (
                ("MainPID", str(live.process.pid + 1), "supervisor disagree"),
                ("NeedDaemonReload", "yes", "uncertain identity"),
                ("ExecStart", "{ path=/opt/other ; }", "does not match native"),
            ):
                overrides[key] = value
                with pytest.raises(update.UpdateError, match=message):
                    update.inventory(binary)
                del overrides[key]
            with monkeypatch.context() as restricted:
                def unavailable(_path):
                    raise PermissionError("unobservable bootstrap metadata")

                restricted.setattr(update, "_items", unavailable)
                assert next(iter(update.inventory(binary).values())).mode == "systemd"

        (service,) = update.inventory(binary).values()
        assert service.mode == ("systemd" if systemd else "foreground")
        assert service.restorable is systemd
        assert service.host.identity.pid == live.process.pid
        assert {h.identity for h in update.exceptions(binary, set())} == {
            service.host.identity,
        }
        assert update.stop_proof(service, binary) is None
        diagnostics = tmp_path / "stop.log"
        client = update.stop(service, binary, diagnostics)
        try:
            assert client.poll() is None
            assert update.stop_proof(service, binary) is None
            # Stand in for the concurrent package build, using its real renderer.
            display = io.StringIO()
            display.isatty = lambda: True
            step = graph.SemanticStep("deb", "build package")
            reporter = graph.ProgressReporter((step,), display)
            capfd.readouterr()
            reporter.emit(graph.ProgressEvent("start", step))
            assert "0/1" in display.getvalue()
            gate.touch()
            assert client.wait(timeout=15) == exit_code, diagnostics.read_text()
            leaked = capfd.readouterr()
            assert leaked.out == leaked.err == ""
            reporter.emit(graph.ProgressEvent("complete", step))
            reporter.finish(True)
            assert "1/1" in display.getvalue()
            assert "delayed stop" not in display.getvalue()
            details = diagnostics.read_text()
            assert "delayed stop stdout" in details
            assert "delayed stop stderr" in details
            assert "service stopped" in details
        finally:
            if client.poll() is None:
                client.kill()
                client.wait(timeout=5)
        proof = update.drain(
            [service], {service.alias: client}, binary, update.Journal(tmp_path)
        )
        assert proof == {service.alias: update.read_receipt(live.locator)["request_id"]}
        stopped = json.loads((tmp_path / "restart-inventory.jsonl").read_text())
        assert stopped["stop_exit"] == exit_code
        assert live.process.wait(timeout=5) == 0
        assert update.inventory(binary)[service.target.alias].mode == "stopped"
        if systemd:
            # Feed the exact real stopped CLI response into restore while
            # retaining the real receipt/process/lock/manager stop proof above.
            expected = object()
            monkeypatch.setattr(update, "installed", lambda: expected)
            starts = []
            monkeypatch.setattr(update, "restart", lambda *args: starts.append(args))
            journal = update.Journal(tmp_path)
            for blocked in (False, True):
                if blocked:
                    (service.target.repo / "retained-wip.txt").write_text("WIP\n")
                assert update.restore(
                    [service], {service.alias: client}, binary, journal, expected,
                )
            assert starts == [(service, binary), (service, binary)]


def test_managed_unit_observation_detects_pending_start_and_unsafe_stop(
    tmp_path,
    monkeypatch,
):
    binary = Path("/usr/bin/devlegate")
    repo = tmp_path / "repo"
    locator = RuntimeLocator(repo, tmp_path / "state", "a" * 64)
    target = ProjectTarget("project", repo / ".env", repo, locator)
    unit = tmp_path / "devlegate-aaaaaaaa.service"
    unit.write_text("managed unit")
    values = {
        "LoadState": "loaded",
        "ActiveState": "inactive",
        "MainPID": "0",
        "Job": "17",
        "FragmentPath": str(unit),
        "DropInPaths": "",
        "NeedDaemonReload": "no",
        "ExecStart": f"{{ path={binary} ; argv[]={binary} ... }}",
        "KillMode": "mixed",
        "KillSignal": "15",
        "TimeoutStopUSec": "infinity",
        "Restart": "no",
    }

    def run(command, **_kwargs):
        payload = ""
        if "show" in command:
            assert command[-1] == unit.name
            payload = "\n".join(f"{name}={value}" for name, value in values.items())
        return subprocess.CompletedProcess(command, 0, payload, "")

    supervisor = SystemdSupervisor(unit_directory=tmp_path, runner=run)
    monkeypatch.setattr(supervisor, "inspect", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(update, "SystemdSupervisor", lambda **_kwargs: supervisor)
    store = SimpleNamespace(supervision_authority=lambda: None)
    monkeypatch.setattr(update, "database_snapshot", lambda _: nullcontext(store))
    monkeypatch.setattr(
        update, "_systemd_authority_established", lambda *_, **_kw: (store, True)
    )
    monkeypatch.setattr(update, "_known_systemd_name", lambda *_: unit.name)
    monkeypatch.setattr(update, "observed_health", lambda _target: None)

    with pytest.raises(update.UpdateError, match="pending manager job"):
        update.observe(target, binary)
    values["Job"] = "0"
    assert update.observe(target, binary).mode == "stopped"
    values["ActiveState"] = "active"
    values["MainPID"] = "100"
    values["TimeoutStopUSec"] = "1min 30s"
    with pytest.raises(update.UpdateError, match="does not match native hosting"):
        update.observe(target, binary)
