# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import hashlib
import io
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).parents[1]
BUILDER = ROOT / "tools" / "build_full_source.py"


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=True, text=True, capture_output=True
    )
    return result.stdout.strip()


def init_repo(path: Path) -> None:
    path.mkdir()
    git(path.parent, "init", "-b", "main", path)
    git(path, "config", "user.name", "Test User")
    git(path, "config", "user.email", "test@example.com")


def commit_all(repo: Path, message: str) -> str:
    git(repo, "add", ".")
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def build(repo: Path, version: str, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "python3",
            str(BUILDER),
            "--repo",
            str(repo),
            "--ref",
            "HEAD",
            "--version",
            version,
            "--output-dir",
            str(output),
        ],
        check=False,
        text=True,
        capture_output=True,
    )


def validate(
    archive: Path, repo: Path, version: str, extract_dir: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "python3",
            str(ROOT / "tools" / "validate_full_source.py"),
            "--archive",
            str(archive),
            "--sidecar",
            str(archive.with_name(f"{archive.name}.sha256")),
            "--repo",
            str(repo),
            "--ref",
            "HEAD",
            "--version",
            version,
            "--extract-dir",
            str(extract_dir),
        ],
        check=False,
        text=True,
        capture_output=True,
    )


def archive_files(archive: Path) -> list[str]:
    with tarfile.open(archive, "r:gz") as tar:
        return tar.getnames()


def test_submodule_archive_is_reproducible_and_self_contained(tmp_path: Path) -> None:
    nano = tmp_path / "nano"
    init_repo(nano)
    (nano / "__init__.py").write_text("VALUE = 'pinned'\n")
    nano_commit = commit_all(nano, "nano")

    project = tmp_path / "project"
    init_repo(project)
    (project / "README.md").write_text("fixture\n")
    git(
        project,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(nano),
        "src/nanoyaml",
    )
    project_commit = commit_all(project, "project")

    first = tmp_path / "first"
    second = tmp_path / "second"
    assert build(project, "v1.2.3", first).returncode == 0
    assert build(project, "v1.2.3", second).returncode == 0
    archive = first / "devlegate-1.2.3-full-source.tar.gz"
    archive_again = second / archive.name
    assert hashlib.sha256(archive.read_bytes()).digest() == hashlib.sha256(
        archive_again.read_bytes()
    ).digest()
    assert archive_files(archive)[0] == "devlegate-1.2.3"
    names = archive_files(archive)
    assert "devlegate-1.2.3/src/nanoyaml/__init__.py" in names
    assert all(".git" not in PurePosixPath(name).parts for name in names)

    with tarfile.open(archive, "r:gz") as tar:
        manifest = tar.extractfile("devlegate-1.2.3/SOURCE-MANIFEST").read().decode()
    assert "release: v1.2.3" in manifest
    assert f"devlegate-commit: {project_commit}" in manifest
    assert f"    commit: {nano_commit}" in manifest
    assert validate(archive, project, "v1.2.3", tmp_path / "extracted").returncode == 0
    assert (first / "devlegate-1.2.3-full-source.tar.gz.sha256").is_file()
    assert (first / f"{archive.name}.sha256").read_text() == (
        f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n"
    )


def test_repository_integration_is_excluded_but_product_templates_remain(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    init_repo(project)
    (project / ".devlegate/templates").mkdir(parents=True)
    (project / ".devlegate/templates/artifacts.toml").write_text(
        '[[artifact]]\nsource = "skills/architect/SKILL.md.tmpl"\n'
        'target = "skills/architect/SKILL.md"\n'
    )
    (project / ".devlegate/templates/skills/architect").mkdir(parents=True)
    (project / ".devlegate/templates/skills/architect/SKILL.md.tmpl").write_text(
        "template\n"
    )
    (project / ".devlegate/project.md").write_text("project integration\n")
    (project / ".env").write_text("SECRET=not-a-product-input\n")
    (project / "skills/architect").mkdir(parents=True)
    (project / "skills/architect/SKILL.md").write_text(
        "<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\n generated\n"
    )
    (project / "src/devlegate/default_templates").mkdir(parents=True)
    (project / "src/devlegate/default_templates/generated_marker.txt").write_text(
        "GENERATED FILE. DO NOT EDIT DIRECTLY.\n"
    )
    resources = project / "src/devlegate/opencode_tools"
    resources.mkdir()
    for path in (ROOT / "src/devlegate/opencode_tools").glob("*.ts"):
        (resources / path.name).write_bytes(path.read_bytes())
    commit_all(project, "integration boundary")
    output = tmp_path / "output"
    assert build(project, "v6.0.0", output).returncode == 0
    names = archive_files(output / "devlegate-6.0.0-full-source.tar.gz")
    assert not any(
        name == "devlegate-6.0.0/.env"
        or "/.devlegate/" in name
        or name.endswith("/skills/architect/SKILL.md")
        for name in names
    )
    assert (
        "devlegate-6.0.0/src/devlegate/default_templates/generated_marker.txt"
        in names
    )
    with tarfile.open(output / "devlegate-6.0.0-full-source.tar.gz") as archive:
        for path in resources.iterdir():
            member = archive.extractfile(
                f"devlegate-6.0.0/src/devlegate/opencode_tools/{path.name}"
            )
            assert member is not None and member.read() == path.read_bytes()


def test_unowned_manifest_target_fails_closed(tmp_path: Path) -> None:
    project = tmp_path / "project"
    init_repo(project)
    templates = project / ".devlegate/templates"
    templates.mkdir(parents=True)
    (templates / "artifacts.toml").write_text(
        '[[artifact]]\nsource = "skills/product.tmpl"\n'
        'target = "skills/product-data/README.md"\n'
    )
    (templates / "skills").mkdir()
    (templates / "skills/product.tmpl").write_text("template\n")
    (project / "skills/product-data").mkdir(parents=True)
    (project / "skills/product-data/README.md").write_text("product\n")
    commit_all(project, "unowned target")

    result = build(project, "v6.1.0", tmp_path / "output")

    assert result.returncode != 0
    assert "not Devlegate-owned" in result.stderr


def test_symlinked_generated_target_parent_fails_closed(tmp_path: Path) -> None:
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    init_repo(project)
    outside.mkdir()
    sentinel = outside / "custom/SKILL.md"
    sentinel.parent.mkdir()
    sentinel.write_text("<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\nexternal\n")
    templates = project / ".devlegate/templates/skills/custom"
    templates.mkdir(parents=True)
    (project / ".devlegate/templates/artifacts.toml").write_text(
        '[[artifact]]\nsource = "skills/custom/SKILL.md.tmpl"\n'
        'target = "skills/custom/SKILL.md"\n'
    )
    (templates / "SKILL.md.tmpl").write_text("template\n")
    (project / "skills").symlink_to(outside, target_is_directory=True)
    commit_all(project, "symlinked generated target parent")

    result = build(project, "v6.1.1", tmp_path / "output")

    assert result.returncode != 0
    assert "contains a symlink" in result.stderr
    assert sentinel.read_text() == (
        "<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\nexternal\n"
    )
    assert not (tmp_path / "output/devlegate-6.1.1-full-source.tar.gz").exists()


def test_fixed_generated_targets_are_excluded_without_manifest(tmp_path: Path) -> None:
    project = tmp_path / "project"
    init_repo(project)
    target = project / "skills/architect/SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("repository integration\n")
    commit_all(project, "fixed integration without manifest")

    output = tmp_path / "output"
    result = build(project, "v6.1.2", output)

    assert result.returncode == 0, result.stderr
    names = archive_files(output / "devlegate-6.1.2-full-source.tar.gz")
    assert "devlegate-6.1.2/skills/architect/SKILL.md" not in names


def test_dynamic_generated_target_is_validated_against_injected_archive(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    init_repo(project)
    templates = project / ".devlegate/templates/skills/custom"
    templates.mkdir(parents=True)
    (project / ".devlegate/templates/artifacts.toml").write_text(
        '[[artifact]]\nsource = "skills/custom/SKILL.md.tmpl"\n'
        'target = "skills/custom/SKILL.md"\n'
    )
    (templates / "SKILL.md.tmpl").write_text("template\n")
    target = project / "skills/custom/SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("<!-- GENERATED FILE. DO NOT EDIT DIRECTLY. -->\ncontent\n")
    commit_all(project, "dynamic generated target")
    output = tmp_path / "output"
    assert build(project, "v6.2.0", output).returncode == 0
    archive = output / "devlegate-6.2.0-full-source.tar.gz"
    injected = output / "injected.tar.gz"
    with tarfile.open(archive, "r:gz") as source, tarfile.open(
        injected, "w:gz"
    ) as target_archive:
        for member in source.getmembers():
            content = source.extractfile(member) if member.isfile() else None
            target_archive.addfile(member, content)
        extra = tarfile.TarInfo("devlegate-6.2.0/skills/custom/SKILL.md")
        payload = b"injected\n"
        extra.size = len(payload)
        target_archive.addfile(extra, io.BytesIO(payload))
    injected.with_name(f"{injected.name}.sha256").write_text(
        f"{hashlib.sha256(injected.read_bytes()).hexdigest()}  {injected.name}\n"
    )

    result = validate(injected, project, "v6.2.0", tmp_path / "injected-extracted")

    assert result.returncode != 0
    assert "repository self-hosting integration" in result.stderr


def test_vendored_tree_is_packaged_without_submodule_manifest(tmp_path: Path) -> None:
    project = tmp_path / "project"
    init_repo(project)
    (project / "src/nanoyaml").mkdir(parents=True)
    (project / "src/nanoyaml/__init__.py").write_text("VALUE = 'vendored'\n")
    commit_all(project, "vendored")
    output = tmp_path / "output"
    assert build(project, "v2.0.0", output).returncode == 0
    archive = output / "devlegate-2.0.0-full-source.tar.gz"
    with tarfile.open(archive, "r:gz") as tar:
        manifest = tar.extractfile("devlegate-2.0.0/SOURCE-MANIFEST").read().decode()
        assert "  - none\n" in manifest
        assert tar.extractfile(
            "devlegate-2.0.0/src/nanoyaml/__init__.py"
        ).read() == b"VALUE = 'vendored'\n"


def test_arbitrary_submodule_is_validated_without_nanoyaml_assumption(
    tmp_path: Path,
) -> None:
    dependency = tmp_path / "dependency"
    init_repo(dependency)
    (dependency / "module.py").write_text("VALUE = 'dependency'\n")
    dependency_commit = commit_all(dependency, "dependency")

    project = tmp_path / "project"
    init_repo(project)
    git(
        project,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(dependency),
        "vendor/otherlib",
    )
    commit_all(project, "other submodule")
    output = tmp_path / "output"
    assert build(project, "v3.0.0", output).returncode == 0
    archive = output / "devlegate-3.0.0-full-source.tar.gz"
    result = validate(archive, project, "v3.0.0", tmp_path / "extracted")
    assert result.returncode == 0, result.stderr
    manifest = (tmp_path / "extracted/devlegate-3.0.0/SOURCE-MANIFEST").read_text()
    assert "path: vendor/otherlib" in manifest
    assert f"    commit: {dependency_commit}" in manifest


def test_nested_submodules_are_recorded_and_materialized(tmp_path: Path) -> None:
    dependency_b = tmp_path / "dependency-b"
    init_repo(dependency_b)
    (dependency_b / "b.py").write_text("VALUE = 'b'\n")
    dependency_b_commit = commit_all(dependency_b, "dependency B")

    dependency_a = tmp_path / "dependency-a"
    init_repo(dependency_a)
    git(
        dependency_a,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(dependency_b),
        "nested/b",
    )
    dependency_a_commit = commit_all(dependency_a, "dependency A")

    project = tmp_path / "project"
    init_repo(project)
    git(
        project,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(dependency_a),
        "vendor/a",
    )
    commit_all(project, "nested project")
    output = tmp_path / "output"
    assert build(project, "v4.0.0", output).returncode == 0
    archive = output / "devlegate-4.0.0-full-source.tar.gz"
    result = validate(archive, project, "v4.0.0", tmp_path / "extracted")
    assert result.returncode == 0, result.stderr
    root = tmp_path / "extracted/devlegate-4.0.0"
    manifest = (root / "SOURCE-MANIFEST").read_text()
    assert f"path: vendor/a\n    commit: {dependency_a_commit}" in manifest
    assert f"path: vendor/a/nested/b\n    commit: {dependency_b_commit}" in manifest
    assert (root / "vendor/a/.gitmodules").is_file()
    assert (root / "vendor/a/nested/b/b.py").is_file()


def test_incomplete_materialization_is_rejected_after_valid_sidecar(
    tmp_path: Path,
) -> None:
    dependency = tmp_path / "dependency"
    init_repo(dependency)
    (dependency / "module.py").write_text("VALUE = 'dependency'\n")
    commit_all(dependency, "dependency")

    project = tmp_path / "project"
    init_repo(project)
    git(
        project,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(dependency),
        "vendor/dependency",
    )
    commit_all(project, "project")
    output = tmp_path / "output"
    assert build(project, "v5.0.0", output).returncode == 0
    valid = output / "devlegate-5.0.0-full-source.tar.gz"
    tampered = output / "devlegate-5.0.0-tampered.tar.gz"
    missing = "devlegate-5.0.0/vendor/dependency/module.py"
    with tarfile.open(valid, "r:gz") as source, tarfile.open(
        tampered, "w:gz"
    ) as target:
        for member in source.getmembers():
            if member.name == missing:
                continue
            content = source.extractfile(member) if member.isfile() else None
            target.addfile(member, content)
    tampered.with_name(f"{tampered.name}.sha256").write_text(
        f"{hashlib.sha256(tampered.read_bytes()).hexdigest()}  {tampered.name}\n"
    )
    result = validate(tampered, project, "v5.0.0", tmp_path / "tampered-extracted")
    assert result.returncode != 0
    assert "missing materialized source entry" in result.stderr


def test_unavailable_gitlink_fails_closed(tmp_path: Path) -> None:
    project = tmp_path / "project"
    init_repo(project)
    (project / ".gitmodules").write_text(
        '[submodule "nanoyaml"]\n\tpath = src/nanoyaml\n\turl = /does/not/exist\n'
    )
    git(project, "add", ".gitmodules")
    fake_sha = "1" * 40
    git(
        project,
        "update-index",
        "--add",
        "--cacheinfo",
        f"160000,{fake_sha},src/nanoyaml",
    )
    git(project, "commit", "-m", "broken gitlink")
    result = build(project, "v1.0.0", tmp_path / "output")
    assert result.returncode != 0
    assert "cannot initialize source submodules" in result.stderr


def test_invalid_version_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    init_repo(project)
    (project / "README.md").write_text("fixture\n")
    commit_all(project, "project")
    result = build(project, "release-1", tmp_path / "output")
    assert result.returncode != 0
    assert "version must match vX.Y.Z or X.Y.Z.devN" in result.stderr


def test_stable_tag_parser_rejects_development_tag(tmp_path: Path) -> None:
    result = build(
        Path(__file__).parents[1], "v0.5.6.dev0", tmp_path / "output"
    )
    assert result.returncode != 0


def test_development_version_is_valid_archive_version(tmp_path: Path) -> None:
    project = tmp_path / "project"
    init_repo(project)
    (project / "README.md").write_text("fixture\n")
    commit_all(project, "project")
    result = build(project, "0.5.6.dev0", tmp_path / "output")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "output/devlegate-0.5.6.dev0-full-source.tar.gz").is_file()
