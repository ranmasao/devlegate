# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from devlegate.agent_protocol import (
    AgentProtocolError,
    RenderContext,
    initialize_project,
    packaged_template_root,
    render_project,
    seed_project_env,
    upgrade_project_templates,
)


def context() -> RenderContext:
    return RenderContext(
        "automation/state",
        "workflow/waiting",
        "workflow/ready",
        "workflow/inspection",
        "workflow/accepted",
        "develop",
    )


def test_init_seeds_templates_manifest_and_natural_targets(tmp_path):
    assert initialize_project(tmp_path, context()) == (2, 2)
    assert (tmp_path / ".devlegate/templates/artifacts.toml").is_file()
    assert (tmp_path / ".devlegate/templates/skills/architect/SKILL.md.tmpl").is_file()
    assert (tmp_path / ".devlegate/templates/skills/reviewer/SKILL.md.tmpl").is_file()
    assert not (tmp_path / ".devlegate/templates/prompts").exists()
    architect = tmp_path / "skills/architect/SKILL.md"
    reviewer = tmp_path / "skills/reviewer/SKILL.md"
    assert "GENERATED FILE. DO NOT EDIT DIRECTLY." in architect.read_text()
    assert "automation/state" in architect.read_text()
    assert "workflow/inspection" in reviewer.read_text()
    assert "devlegate/control" not in reviewer.read_text()
    assert "`main`" not in reviewer.read_text()
    assert not (tmp_path / ".devlegate/generated").exists()
    for content in (architect.read_text(), reviewer.read_text()):
        assert "GENERATED FILE" in content
        assert ".env" not in content
        assert ".devlegate/project.md" in content


def test_init_does_not_overwrite_custom_templates(tmp_path):
    initialize_project(tmp_path, context())
    template = tmp_path / ".devlegate/templates/skills/architect/SKILL.md.tmpl"
    template.write_text(template.read_text() + "\nCUSTOM PROJECT RULE\n")

    assert initialize_project(tmp_path, context()) == (2, 1)
    assert "CUSTOM PROJECT RULE" in (
        tmp_path / "skills/architect/SKILL.md"
    ).read_text()
    manifest = tmp_path / ".devlegate/templates/artifacts.toml"
    manifest_before = manifest.read_bytes()
    initialize_project(tmp_path, context())
    assert manifest.read_bytes() == manifest_before


def test_upgrade_preserves_old_templates_until_explicit_update(tmp_path):
    initialize_project(tmp_path, context())
    architect_template = (
        tmp_path / ".devlegate/templates/skills/architect/SKILL.md.tmpl"
    )
    reviewer_template = (
        tmp_path / ".devlegate/templates/skills/reviewer/SKILL.md.tmpl"
    )
    architect_template.write_text("# Old Architect Protocol\n")
    reviewer_template.write_text("# Old Reviewer Protocol\n")
    old_architect = tmp_path / "skills/architect/SKILL.md"
    old_reviewer = tmp_path / "skills/reviewer/SKILL.md"
    old_architect.write_text(
        "<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\n\n"
        "# Old Architect Protocol\n"
    )
    old_reviewer.write_text(
        "<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\n\n"
        "# Old Reviewer Protocol\n"
    )

    initialize_project(tmp_path, context())

    assert architect_template.read_text() == "# Old Architect Protocol\n"
    assert reviewer_template.read_text() == "# Old Reviewer Protocol\n"
    assert old_architect.read_text() == (
        "<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\n\n"
        "# Old Architect Protocol\n"
    )
    assert old_reviewer.read_text() == (
        "<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\n\n"
        "# Old Reviewer Protocol\n"
    )

    root = packaged_template_root()
    architect_template.write_bytes(
        (root / "skills/architect/SKILL.md.tmpl").read_bytes()
    )
    reviewer_template.write_bytes(
        (root / "skills/reviewer/SKILL.md.tmpl").read_bytes()
    )
    assert render_project(tmp_path, context()) == (2, 2)
    assert ".devlegate/project.md" in old_architect.read_text()
    assert ".devlegate/project.md" in old_reviewer.read_text()


def test_managed_template_upgrade_is_compare_and_swap_and_idempotent(
    tmp_path, monkeypatch
):
    initialize_project(tmp_path, context())
    packaged = tmp_path / "packaged"
    shutil.copytree(packaged_template_root(), packaged)
    architect = packaged / "skills/architect/SKILL.md.tmpl"
    architect.write_text(architect.read_text() + "\nUPGRADED PROTOCOL\n")
    reviewer = packaged / "skills/reviewer/SKILL.md.tmpl"
    reviewer.write_text(reviewer.read_text() + "\nUPGRADED REVIEW PROTOCOL\n")
    monkeypatch.setattr(
        "devlegate.agent_protocol.packaged_template_root", lambda: packaged
    )

    assert upgrade_project_templates(tmp_path, context()) == (2, 2, 2)
    assert "UPGRADED PROTOCOL" in (
        tmp_path / "skills/architect/SKILL.md"
    ).read_text()
    assert "UPGRADED REVIEW PROTOCOL" in (
        tmp_path / "skills/reviewer/SKILL.md"
    ).read_text()
    assert upgrade_project_templates(tmp_path, context()) == (2, 0, 0)
    assert upgrade_project_templates(tmp_path, context(), check=True) == (2, 0, 0)


def test_rendered_role_contracts_keep_completion_and_review_authority_separate(
    tmp_path,
):
    initialize_project(tmp_path, context())

    architect = (tmp_path / "skills/architect/SKILL.md").read_text()
    reviewer = (tmp_path / "skills/reviewer/SKILL.md").read_text()

    assert "bounded, coherent replacement slices" in architect
    assert "not a local\nchecklist or one safe patch" in architect
    for requirement in (
        "responsibility that changes", "selected replacement", "to retire",
        "retained invariants", "independently integrable replacements",
        "a coherent slice may require more than\none execution",
        "Settle material choices sufficiently\nbefore admission",
        "research/design", "not adoption of a new architecture",
    ):
        assert requirement in architect
    assert "complete canonical assignment and the\ncumulative evidence" in reviewer
    assert "`completed` claim does not\nreplace this assessment" in reviewer
    assert "does not excuse\nunmet requirements" in reviewer
    for requirement in (
        "cumulative change against the admitted base and current requirements",
        "not\nonly the last patch or a green suite", "predecessor retirement",
        "safe intermediate WIP", "successive REWORKs", "Curator",
        "violated requirements and observable outcomes", "nonterminal",
        "reassess and continue the whole assignment", "honest stopping claim",
    ):
        assert requirement in reviewer
    for role in (architect, reviewer):
        assert "self-contained" in role
        assert "accessible source locations" in role
        assert "technical dependencies" in role
        assert "control/verification context" in role
        assert "BASE, HEAD, HEAD-N, WORKTREE" in role
        assert "hosted CI" not in role


def test_reviewer_priorities_and_repository_artifacts_agree(tmp_path):
    root = Path(__file__).resolve().parents[1]
    receipt = json.loads(
        (root / ".devlegate/templates/.devlegate-defaults.json").read_text()
    )

    repository_context = RenderContext(
        "devlegate/control", "kanban/backlog", "kanban/todo", "kanban/review",
        "kanban/done", "release/0.5.8",
    )
    initialize_project(tmp_path, repository_context)
    for role in ("architect", "reviewer"):
        relative = f"skills/{role}/SKILL.md.tmpl"
        packaged = (packaged_template_root() / relative).read_bytes()
        managed = root / ".devlegate/templates" / relative
        assert managed.read_bytes() == packaged
        assert receipt["sources"][relative] == hashlib.sha256(packaged).hexdigest()
        target = f"skills/{role}/SKILL.md"
        assert (root / target).read_bytes() == (tmp_path / target).read_bytes()
    generated = (tmp_path / "skills/reviewer/SKILL.md").read_bytes()
    reviewer = generated.decode()
    for instruction in (
        "Primary acceptance-blocking outcome and next action",
        "concrete\n   implementation boundary",
        "suggested next verifiable action",
        "Mandatory dependent checks",
        "order other\n   mandatory findings by dependency and priority",
        "Optional/non-blocking improvements",
        "polish cannot displace the blocking work",
        "do not require unsafe implementation-first work",
        "do not waive any canonical acceptance criterion",
        "Review the whole ticket independently",
        "do not quietly broaden\nits specification",
        "reviews/T/<execution-id>.md",
        "Never modify or delete a published review artifact",
        "current feedback is injected into\nthe worker prompt by Devlegate",
    ):
        assert instruction in reviewer


def test_priority_contract_managed_upgrade_is_read_only_until_applied(
    tmp_path, monkeypatch
):
    current = packaged_template_root()
    previous = tmp_path / "previous-package"
    shutil.copytree(current, previous)
    source = previous / "skills/reviewer/SKILL.md.tmpl"
    content = source.read_text()
    start = content.index("Put focused, actionable REWORK feedback")
    end = content.index("Never modify or delete a published review artifact")
    source.write_text(content[:start] + "Put focused feedback here.\n" + content[end:])
    monkeypatch.setattr(
        "devlegate.agent_protocol.packaged_template_root", lambda: previous
    )
    project = tmp_path / "project"
    initialize_project(project, context())
    paths = [
        project / ".devlegate/templates/skills/reviewer/SKILL.md.tmpl",
        project / ".devlegate/templates/.devlegate-defaults.json",
        project / "skills/reviewer/SKILL.md",
    ]
    before = [path.read_bytes() for path in paths]
    monkeypatch.setattr(
        "devlegate.agent_protocol.packaged_template_root", lambda: current
    )
    with pytest.raises(AgentProtocolError, match="have a packaged update"):
        upgrade_project_templates(project, context(), check=True)
    assert [path.read_bytes() for path in paths] == before
    assert upgrade_project_templates(project, context()) == (2, 1, 1)
    expected_source = current / "skills/reviewer/SKILL.md.tmpl"
    assert paths[0].read_bytes() == expected_source.read_bytes()
    assert "Primary acceptance-blocking outcome" in paths[2].read_text()
    assert upgrade_project_templates(project, context(), check=True) == (2, 0, 0)
    assert render_project(project, context(), check=True) == (2, 0)


@pytest.mark.parametrize("check", [False, True])
def test_managed_template_upgrade_refuses_customized_source(
    tmp_path, monkeypatch, check
):
    initialize_project(tmp_path, context())
    local = tmp_path / ".devlegate/templates/skills/reviewer/SKILL.md.tmpl"
    local.write_text(local.read_text() + "\nPROJECT OVERRIDE\n")
    packaged = tmp_path / "packaged"
    shutil.copytree(packaged_template_root(), packaged)
    reviewer = packaged / "skills/reviewer/SKILL.md.tmpl"
    reviewer.write_text(reviewer.read_text() + "\nUPGRADED PROTOCOL\n")
    monkeypatch.setattr(
        "devlegate.agent_protocol.packaged_template_root", lambda: packaged
    )

    paths = [path for path in tmp_path.rglob("*") if path.is_file()]
    before = {path: path.read_bytes() for path in paths}
    with pytest.raises(AgentProtocolError, match="customized; no files were changed"):
        upgrade_project_templates(tmp_path, context(), check=check)
    assert {path: path.read_bytes() for path in paths} == before
    assert "PROJECT OVERRIDE" in local.read_text()
    assert "UPGRADED PROTOCOL" not in local.read_text()


def test_init_does_not_receipt_preexisting_custom_template(tmp_path):
    custom = tmp_path / ".devlegate/templates/skills/architect/SKILL.md.tmpl"
    custom.parent.mkdir(parents=True)
    custom.write_text("# Project-owned Architect override\n")

    initialize_project(tmp_path, context())

    assert not (tmp_path / ".devlegate/templates/.devlegate-defaults.json").exists()
    with pytest.raises(AgentProtocolError, match="customized; no files were changed"):
        upgrade_project_templates(tmp_path, context())
    assert custom.read_text() == "# Project-owned Architect override\n"


def test_seed_project_env_is_packaged_and_byte_preserving(tmp_path):
    env = tmp_path / ".env"
    assert seed_project_env(env)
    first = env.read_bytes()
    assert b"OPENCODE_MODEL=" in first
    assert b"leave empty until a model is selected" in first
    assert not seed_project_env(env)
    assert env.read_bytes() == first


def test_init_conflict_abort_preflights_all_targets(tmp_path):
    initialize_project(tmp_path, context())
    first = tmp_path / "skills/architect/SKILL.md"
    second = tmp_path / "skills/reviewer/SKILL.md"
    first.write_text("foreign\n")
    before = second.read_bytes()

    with pytest.raises(AgentProtocolError, match="will not be clobbered"):
        initialize_project(tmp_path, context())
    assert first.read_text() == "foreign\n"
    assert second.read_bytes() == before


def test_init_conflict_backup_is_deterministic_and_never_overwrites(tmp_path):
    initialize_project(tmp_path, context())
    target = tmp_path / "skills/architect/SKILL.md"
    target.write_text("foreign\n")
    state = tmp_path / "state"
    backup = (
        state
        / "backups"
        / hashlib.sha256(str(tmp_path.resolve()).encode()).hexdigest()
        / "skills/architect/SKILL.md"
    )

    assert initialize_project(tmp_path, context(), conflicts="backup", state_dir=state)
    assert backup.read_text() == "foreign\n"
    target.write_text("changed\n")
    with pytest.raises(AgentProtocolError, match="backup already exists"):
        initialize_project(tmp_path, context(), conflicts="backup", state_dir=state)
    assert target.read_text() == "changed\n"


def test_init_abort_reports_all_foreign_targets_before_writing(tmp_path):
    initialize_project(tmp_path, context())
    first = tmp_path / "skills/architect/SKILL.md"
    second = tmp_path / "skills/reviewer/SKILL.md"
    first.write_text("foreign architect\n")
    second.write_text("foreign reviewer\n")

    with pytest.raises(AgentProtocolError) as error:
        initialize_project(tmp_path, context())

    message = str(error.value)
    assert "skills/architect/SKILL.md" in message
    assert "skills/reviewer/SKILL.md" in message
    assert first.read_text() == "foreign architect\n"
    assert second.read_text() == "foreign reviewer\n"


def test_init_conflict_replace_replaces_foreign_target(tmp_path):
    initialize_project(tmp_path, context())
    target = tmp_path / "skills/architect/SKILL.md"
    target.write_text("foreign\n")

    initialize_project(tmp_path, context(), conflicts="replace")
    assert "GENERATED FILE. DO NOT EDIT DIRECTLY." in target.read_text()


def test_render_is_deterministic_and_check_is_read_only(tmp_path):
    initialize_project(tmp_path, context())
    generated = tmp_path / "skills/reviewer/SKILL.md"
    before = generated.read_bytes()
    assert render_project(tmp_path, context()) == (2, 0)
    assert generated.read_bytes() == before
    assert render_project(tmp_path, context(), check=True) == (2, 0)
    template = tmp_path / ".devlegate/templates/skills/reviewer/SKILL.md.tmpl"
    template.write_text(template.read_text() + "\nchanged\n")
    with pytest.raises(AgentProtocolError, match="stale"):
        render_project(tmp_path, context(), check=True)
    assert generated.read_bytes() == before


def test_custom_target_mapping_and_recognized_target_update(tmp_path):
    initialize_project(tmp_path, context())
    manifest = tmp_path / ".devlegate/templates/artifacts.toml"
    manifest.write_text(
        '[[artifact]]\nsource = "skills/architect/SKILL.md.tmpl"\n'
        'target = "docs/architect.md"\n\n'
        '[[artifact]]\nsource = "skills/reviewer/SKILL.md.tmpl"\n'
        'target = "docs/reviewer.md"\n'
    )

    assert render_project(tmp_path, context()) == (2, 2)
    assert (tmp_path / "docs/architect.md").is_file()
    template = tmp_path / ".devlegate/templates/skills/architect/SKILL.md.tmpl"
    template.write_text(template.read_text() + "\ncustomized\n")
    assert render_project(tmp_path, context()) == (2, 1)
    assert "customized" in (tmp_path / "docs/architect.md").read_text()


@pytest.mark.parametrize("template_text", ["{{ UNKNOWN }}", "{{ workflow.todo_path"])
def test_unknown_and_malformed_variables_fail_closed(tmp_path, template_text):
    initialize_project(tmp_path, context())
    template = tmp_path / ".devlegate/templates/skills/architect/SKILL.md.tmpl"
    template.write_text(template_text)

    with pytest.raises(AgentProtocolError):
        render_project(tmp_path, context())


def test_render_rejects_symlinked_protocol_root(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / ".devlegate").symlink_to(real, target_is_directory=True)

    with pytest.raises(AgentProtocolError, match="symlinked"):
        initialize_project(tmp_path, context())


def test_render_rejects_symlinked_template_leaf(tmp_path):
    initialize_project(tmp_path, context())
    source = tmp_path / ".devlegate/templates/skills/architect/SKILL.md.tmpl"
    target = tmp_path / "outside.tmpl"
    target.write_text("outside\n")
    source.unlink()
    source.symlink_to(target)

    with pytest.raises(AgentProtocolError, match="template path"):
        render_project(tmp_path, context())


@pytest.mark.parametrize(
    "target",
    ["", "/outside.md", "../outside.md", ".git/config", "skills/../x.md"],
)
def test_manifest_rejects_unsafe_targets(tmp_path, target):
    initialize_project(tmp_path, context())
    manifest = tmp_path / ".devlegate/templates/artifacts.toml"
    manifest.write_text(
        '[[artifact]]\nsource = "skills/architect/SKILL.md.tmpl"\n'
        f"target = {target!r}\n"
    )

    with pytest.raises(AgentProtocolError, match="manifest target"):
        render_project(tmp_path, context())


def test_manifest_rejects_duplicate_targets(tmp_path):
    initialize_project(tmp_path, context())
    manifest = tmp_path / ".devlegate/templates/artifacts.toml"
    manifest.write_text(
        '[[artifact]]\nsource = "skills/architect/SKILL.md.tmpl"\n'
        'target = "same.md"\n\n'
        '[[artifact]]\nsource = "skills/reviewer/SKILL.md.tmpl"\n'
        'target = "same.md"\n'
    )

    with pytest.raises(AgentProtocolError, match="duplicate"):
        render_project(tmp_path, context())


def test_unrelated_existing_target_is_not_clobbered(tmp_path):
    initialize_project(tmp_path, context())
    target = tmp_path / "skills/architect/SKILL.md"
    target.write_text("project file\n")

    with pytest.raises(AgentProtocolError, match="not be clobbered"):
        render_project(tmp_path, context())
    assert target.read_text() == "project file\n"


def test_target_symlink_escape_is_rejected(tmp_path):
    initialize_project(tmp_path, context())
    outside = tmp_path / "outside"
    outside.mkdir()
    manifest = tmp_path / ".devlegate/templates/artifacts.toml"
    manifest.write_text(
        '[[artifact]]\nsource = "skills/architect/SKILL.md.tmpl"\n'
        'target = "escape/SKILL.md"\n'
    )
    (tmp_path / "escape").symlink_to(outside, target_is_directory=True)

    with pytest.raises(AgentProtocolError, match="target path"):
        render_project(tmp_path, context())


def _replace_manifest_with_external_symlink(tmp_path):
    initialize_project(tmp_path, context())
    manifest = tmp_path / ".devlegate/templates/artifacts.toml"
    external = tmp_path.parent / "external-artifacts.toml"
    external.write_text(
        '[[artifact]]\nsource = "skills/architect/SKILL.md.tmpl"\n'
        'target = "external-target.md"\n'
    )
    manifest.unlink()
    manifest.symlink_to(external)
    return manifest, external


@pytest.mark.parametrize("check", [False, True])
def test_render_rejects_symlinked_manifest_without_using_external_mapping(
    tmp_path, check
):
    manifest, external = _replace_manifest_with_external_symlink(tmp_path)
    target = tmp_path / "skills/architect/SKILL.md"
    before = target.read_bytes()

    with pytest.raises(AgentProtocolError, match="unsafe symlinked artifact manifest"):
        render_project(tmp_path, context(), check=check)

    assert manifest.is_symlink()
    assert external.is_file()
    assert target.read_bytes() == before
    assert not (tmp_path / "external-target.md").exists()


def test_init_rejects_symlinked_manifest_without_replacing_it(tmp_path):
    manifest, external = _replace_manifest_with_external_symlink(tmp_path)

    with pytest.raises(AgentProtocolError, match="unsafe symlinked artifact manifest"):
        initialize_project(tmp_path, context())

    assert manifest.is_symlink()
    assert external.is_file()
