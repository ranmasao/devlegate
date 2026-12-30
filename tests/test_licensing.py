# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

import pytest

from devlegate import __version__
from tools import build_distribution as DISTRIBUTION
from tools import build_standalone as STANDALONE

ROOT = Path(__file__).parents[1]
DEFAULT_TEMPLATE_FILES = {
    "default_templates/.env.example",
    "default_templates/artifacts.toml",
    "default_templates/generated_marker.txt",
    "default_templates/project_context.md",
    "default_templates/prompts/core_contract.txt",
    "default_templates/prompts/engineering.txt",
    "default_templates/prompts/change_explorer.txt",
    "default_templates/prompts/blackboard.txt",
    "default_templates/prompts/fresh.txt",
    "default_templates/prompts/resume.txt",
    "default_templates/prompts/rework.txt",
    "default_templates/skills/architect/SKILL.md.tmpl",
    "default_templates/skills/reviewer/SKILL.md.tmpl",
}
HEADER = (
    "# Copyright (c) 2026 Daniil Romanov\n"
    "# Licensed under the EUPL-1.2.\n"
    "# SPDX-License-Identifier: EUPL-1.2\n"
)


def source_files() -> list[Path]:
    return [
        *sorted(
            path
            for path in (ROOT / "src/devlegate").rglob("*.py")
            if "_vendor/nanoyaml" not in path.as_posix()
        ),
        *sorted((ROOT / "tests").glob("*.py")),
        *sorted((ROOT / "tools").glob("*.py")),
        ROOT / "dev",
        ROOT / "tools/build-full-source",
    ]


def test_devlegate_owned_source_has_exact_eupl_header() -> None:
    for path in source_files():
        text = path.read_text(encoding="utf-8")
        expected = HEADER
        if text.startswith("#!"):
            expected = text.splitlines(keepends=True)[0] + HEADER
        assert text.startswith(expected), path


def test_external_and_copyable_scopes_are_excluded_from_eupl_header_check() -> None:
    vendor = ROOT / "src/devlegate/_vendor/nanoyaml"
    assert not list(vendor.rglob("*.py")) or all(
        not path.read_text(encoding="utf-8").startswith(HEADER)
        for path in vendor.rglob("*.py")
    )
    templates = list((ROOT / "src/devlegate/default_templates").rglob("*"))
    assert templates
    assert all(
        "SPDX-License-Identifier: EUPL-1.2" not in path.read_text(encoding="utf-8")
        for path in templates
        if path.is_file()
    )
    guide = (ROOT / "LICENSING.md").read_text(encoding="utf-8")
    assert "`src/devlegate/default_templates/**`" in guide
    assert "`src/devlegate/_vendor/nanoyaml/**`" in guide
    assert "CC0-1.0" in guide


def test_required_legal_files_and_version_exist() -> None:
    assert (ROOT / "LICENSE").is_file()
    assert (ROOT / "LICENSES/CC0-1.0.txt").is_file()
    assert (ROOT / "LICENSING.md").is_file()
    assert (ROOT / "NOTICE").is_file()
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert metadata["project"]["version"] == "0.5.8.dev0"
    assert metadata["project"]["requires-python"] == ">=3.12"
    assert __version__ == metadata["project"]["version"]
    assert metadata["project"]["license"] == "EUPL-1.2 AND CC0-1.0 AND MIT"
    assert metadata["project"]["license-files"] == [
        "LICENSE",
        "NOTICE",
        "LICENSING.md",
        "LICENSES/*",
        "src/devlegate/_vendor/nanoyaml/LICENSE",
    ]
    assert "license = {text" not in (ROOT / "pyproject.toml").read_text()
    assert tomllib.loads((ROOT / "pyproject.toml").read_text())["build-system"][
        "requires"
    ] == ["setuptools>=77.0.3"]


def test_copyable_static_material_is_not_embedded_in_eupl_source() -> None:
    project_context = (ROOT / "src/devlegate/project_context.py").read_text()
    agent_protocol = (ROOT / "src/devlegate/agent_protocol.py").read_text()
    worker_prompt = (ROOT / "src/devlegate/worker_prompt.py").read_text()
    assert "# Devlegate project context" not in project_context
    assert "GENERATED FILE. DO NOT EDIT DIRECTLY." not in agent_protocol
    assert "You are an implementation worker." not in worker_prompt
    assert "Implement the assigned work in the current workspace." not in worker_prompt

    templates = ROOT / "src/devlegate/default_templates"
    assert (templates / "project_context.md").is_file()
    assert (templates / "generated_marker.txt").is_file()
    assert (templates / "prompts/core_contract.txt").is_file()
    assert (templates / "prompts/fresh.txt").is_file()
    assert (templates / "prompts/resume.txt").is_file()
    assert (templates / "prompts/rework.txt").is_file()


def _copy_build_source(source: Path, target: Path) -> None:
    target.mkdir()
    for name in ("pyproject.toml", "MANIFEST.in", "README.md", "LICENSE", "NOTICE",
                 "LICENSING.md", "CONTRIBUTING.md", "DCO"):
        shutil.copy2(source / name, target / name)
    shutil.copytree(source / "LICENSES", target / "LICENSES")
    shutil.copytree(
        source / "src", target / "src",
        ignore=shutil.ignore_patterns("*.egg-info", "__pycache__", "*.pyc"),
    )


def _build_distribution_artifacts(root: Path, source: Path = ROOT) -> tuple[Path, Path]:
    output = root / "artifacts"
    output.mkdir()
    build_source = root / "source"
    _copy_build_source(source, build_source)
    backend = root / "backend"
    backend.mkdir()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "--target",
            str(backend),
            "setuptools==77.0.3",
            "packaging>=24.2",
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(backend), environment.get("PYTHONPATH", "")]
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-build-isolation",
            "--no-deps",
            "--disable-pip-version-check",
            "--wheel-dir",
            str(output),
            str(build_source),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=environment,
    )
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from setuptools.build_meta import build_sdist; import sys; "
            "build_sdist(sys.argv[1])",
            str(output),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=environment,
        cwd=build_source,
    )
    return next(output.glob("*.whl")), next(output.glob("*.tar.gz"))


def test_build_metadata_is_isolated_from_observer(tmp_path, monkeypatch) -> None:
    observer = tmp_path / "coverage-equivalent" / "observer"
    observer.parent.mkdir()
    _copy_build_source(ROOT, observer)
    # The observer changes build metadata, never Python payloads. Prove the
    # complete source inventory and bytes before importing from this alias.
    canonical = ROOT / "src/devlegate"
    copied = observer / "src/devlegate"
    sources = {path.relative_to(canonical) for path in canonical.rglob("*.py")}
    assert {path.relative_to(copied) for path in copied.rglob("*.py")} == sources
    for name in sources:
        assert (copied / name).read_bytes() == (canonical / name).read_bytes(), name
    site = tmp_path / "site"
    dist = site / f"devlegate-{__version__}.dist-info"
    dist.mkdir(parents=True)
    (dist / "METADATA").write_text(f"Name: devlegate\nVersion: {__version__}\n")
    (dist / "INSTALLER").write_text("pip\n")
    (dist / "direct_url.json").write_text(json.dumps({
        "url": observer.as_uri(), "dir_info": {"editable": True},
    }))
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(observer / "src"), str(site)]),
    }

    def observe():
        result = subprocess.run(
            [sys.executable, "-m", "devlegate", "version", "--json"],
            cwd=tmp_path, env=env, check=True, capture_output=True, text=True,
        )
        return json.loads(result.stdout)["distribution"]

    expected = observe()
    assert (expected["installer"], expected["editable"], expected["direct_url"]) == (
        "pip", "yes", "present"
    )
    run = subprocess.run

    def interleaved(*args, **kwargs):
        result = run(*args, **kwargs)
        command = args[0]
        if "wheel" in command or any("build_sdist" in str(arg) for arg in command):
            assert observe() == expected
        return result

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", interleaved)
        _build_distribution_artifacts(tmp_path, observer)
    assert observe() == expected

    # Reproduce the old boundary in a disposable checkout, not the real one.
    backend_env = {**env, "PYTHONPATH": str(tmp_path / "backend")}
    run(
        [sys.executable, "-c", "from setuptools.build_meta import build_sdist; "
         "import sys; build_sdist(sys.argv[1])", str(tmp_path / "artifacts")],
        cwd=observer, env=backend_env, check=True, capture_output=True,
    )
    assert observe()["installer"] == "unknown"
    shutil.rmtree(observer / "src/devlegate.egg-info")
    assert observe() == expected


def test_built_wheel_and_sdist_carry_complete_license_boundaries(tmp_path) -> None:
    wheel, sdist = _build_distribution_artifacts(tmp_path)
    installed = tmp_path / "coverage-equivalent" / "installed"
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        resources = {
            path.relative_to(ROOT / "src").as_posix(): path.read_bytes()
            for path in (ROOT / "src/devlegate/opencode_tools").glob("*.ts")
        }
        assert resources
        for name, payload in resources.items():
            assert archive.read(name) == payload
        dist_info = next(name for name in names if name.endswith(".dist-info/METADATA"))
        metadata = Parser().parsestr(archive.read(dist_info).decode("utf-8"))
        assert metadata["Version"] == __version__
        assert metadata["Requires-Python"] == ">=3.12"
        expected_license_files = {
            "LICENSE",
            "NOTICE",
            "LICENSING.md",
            "LICENSES/CC0-1.0.txt",
            "src/devlegate/_vendor/nanoyaml/LICENSE",
        }
        assert metadata.get("License-Expression") == (
            "EUPL-1.2 AND CC0-1.0 AND MIT"
        )
        assert set(metadata.get_all("License-File")) == expected_license_files
        assert all(
            f"{dist_info.removesuffix('/METADATA')}/licenses/{path}" in names
            for path in expected_license_files
        )
        assert "devlegate/_vendor/nanoyaml/LICENSE" in names
        assert "MIT License" in archive.read(
            "devlegate/_vendor/nanoyaml/LICENSE"
        ).decode()
        template_names = {
            name.removeprefix("devlegate/")
            for name in names
            if name.startswith("devlegate/default_templates/")
        }
        assert template_names == DEFAULT_TEMPLATE_FILES
        assert not any(
            "SPDX-License-Identifier: EUPL-1.2" in archive.read(name).decode("utf-8")
            for name in names
            if name.startswith("devlegate/default_templates/")
            if not name.endswith("/")
        )
        # Coverage aliases this extraction to the checkout. Prove the Python
        # payload matches before running any code from the aliased path.
        for name in sorted(names):
            if name.startswith("devlegate/") and name.endswith(".py"):
                assert archive.read(name) == (ROOT / "src" / name).read_bytes(), name
        archive.extractall(installed)

    with tarfile.open(sdist) as archive:
        names = set(archive.getnames())
        root = next(name for name in names if name.endswith("/pyproject.toml")).rsplit(
            "/", 1
        )[0]
        expected = {
            f"{root}/LICENSE",
            f"{root}/NOTICE",
            f"{root}/LICENSING.md",
            f"{root}/LICENSES/CC0-1.0.txt",
            f"{root}/CONTRIBUTING.md",
            f"{root}/DCO",
            f"{root}/src/devlegate/_vendor/nanoyaml/LICENSE",
            f"{root}/src/devlegate/default_templates/project_context.md",
            f"{root}/src/devlegate/default_templates/prompts/core_contract.txt",
        }
        assert expected <= names
        for name, payload in resources.items():
            member = archive.extractfile(f"{root}/src/{name}")
            assert member is not None and member.read() == payload
        assert {
            member.name.removeprefix(f"{root}/src/devlegate/")
            for member in archive.getmembers()
            if member.isfile()
            and member.name.startswith(f"{root}/src/devlegate/default_templates/")
        } == DEFAULT_TEMPLATE_FILES
        member = archive.extractfile(
            f"{root}/src/devlegate/_vendor/nanoyaml/LICENSE"
        )
        assert member is not None and b"MIT License" in member.read()

    subprocess.run(
        [sys.executable, "-I", "-c", """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from devlegate.opencode_adapter import blackboard_tool, comparison_tool, revisions_tool
from devlegate.worker_prompt import (
    WorkDirective, WorkerPromptInput, build_worker_prompt,
)
path = Path('/unused.sock')
assert 'List available virtual task checkpoints' in revisions_tool(path, 'token')
for operation in ('changes', 'diff', 'check'):
    assert f'operation: "{operation}"' in comparison_tool(path, 'token', operation)
assert 'read only relevant IDs' in blackboard_tool(path, 'token')
prompt = build_worker_prompt(WorkerPromptInput('Work', WorkDirective.RESUME,
                                             blackboard_available=True))
assert 'optional ticket-local history' in prompt
""", str(installed)],
        cwd=tmp_path, check=True, capture_output=True,
    )

    # Exercise Traversable resources both after wheel extraction and via zipimport.
    # Neither interpreter may fall back to the source checkout's package.
    probe = ROOT / "tools/probe_opencode_preparation.py"
    for package_path in (installed, wheel):
        subprocess.run(
            [sys.executable, "-I", "-c", "import runpy, sys; "
             "sys.path.insert(0, sys.argv[1]); "
             "runpy.run_path(sys.argv[2], run_name='__main__')",
             str(package_path), str(probe)],
            cwd=tmp_path, check=True, capture_output=True,
        )


def _distribution_source() -> DISTRIBUTION.Source:
    # These boundary tests validate archive contents, not repository history.
    return DISTRIBUTION.Source(ROOT, "0" * 40, __version__, sys.executable)


def test_real_isolated_install_preparation_proof(tmp_path, monkeypatch) -> None:
    wheel, sdist = _build_distribution_artifacts(tmp_path)
    hostile = tmp_path / "hostile"
    (hostile / "devlegate").mkdir(parents=True)
    (hostile / "devlegate/__init__.py").write_text(
        "raise AssertionError('ambient package imported')\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(hostile))
    monkeypatch.setenv("PYTHONHOME", str(hostile))
    monkeypatch.setenv("VIRTUAL_ENV", str(hostile))
    monkeypatch.setenv("PEX_PATH", str(hostile))
    evidence = io.StringIO()
    monkeypatch.setattr(DISTRIBUTION, "_ACTIVE_EVIDENCE", evidence)
    for kind, path in (("wheel", wheel), ("sdist", sdist)):
        work = tmp_path / kind
        work.mkdir()
        DISTRIBUTION.prove_python_install(
            DISTRIBUTION.Artifact(path, kind), _distribution_source(), work,
        )
        # Inspect the exact proof interpreter independently of the source tree.
        result = subprocess.run(
            [str(work / f"proof-{kind}/bin/python"), "-I", "-c",
             "import devlegate, sys; from pathlib import Path; "
             "assert Path(devlegate.__file__).is_relative_to(sys.prefix); "
             "print(devlegate.__file__)"],
            cwd=hostile, check=True, capture_output=True, text=True,
        )
        assert str(work / f"proof-{kind}") in result.stdout
    assert evidence.getvalue().count(
        "installed OpenCode preparation and resource materialization passed"
    ) == 2

    # A CLI that still starts is insufficient: missing packaged tools must fail
    # through the real installed preparation probe and retain its diagnostics.
    broken = tmp_path / "broken"
    broken.mkdir()
    broken_wheel = broken / wheel.name
    with zipfile.ZipFile(wheel) as source, zipfile.ZipFile(broken_wheel, "w") as target:
        for info in source.infolist():
            if info.filename != "devlegate/opencode_tools/report.ts":
                target.writestr(info, source.read(info.filename))
    with pytest.raises(DISTRIBUTION.DistributionError, match="report.ts"):
        DISTRIBUTION.prove_python_install(
            DISTRIBUTION.Artifact(broken_wheel, "wheel"),
            _distribution_source(), broken,
        )
    assert "FileNotFoundError" in evidence.getvalue()


def test_built_standalone_materializes_opencode_resources(tmp_path) -> None:
    wheel, _sdist = _build_distribution_artifacts(tmp_path)
    tools = tmp_path / "tools"
    _pex_wheel, pex_runtime, _tool_wheels, assets_url = (
        STANDALONE.download_packaging_tools(sys.executable, tools)
    )
    artifact = tmp_path / "devlegate.scie"
    STANDALONE.build_scie(
        wheel, wheel.parent, tools, pex_runtime, sys.executable, artifact,
        tools / STANDALONE.SCIENCE_ASSET, assets_url, tmp_path / "build", "0",
    )
    proof = tmp_path / "standalone-proof"
    proof.mkdir()
    environment = STANDALONE.artifact_environment(
        proof, Path(shutil.which("git")), Path(shutil.which("true")),
    )
    environment["PEX_INTERPRETER"] = "1"
    result = STANDALONE.run(
        [str(artifact), "-c", "import devlegate; print(devlegate.__file__)"],
        cwd=proof, env=environment,
    )
    installed = Path(result.stdout.strip())
    assert installed.is_relative_to(proof)
    assert "installed_wheels" in installed.parts
    assert wheel.name in installed.parts
    result = STANDALONE.run(
        [str(artifact), str(ROOT / "tools/probe_opencode_preparation.py")],
        cwd=proof, env=environment,
    )
    assert "installed OpenCode preparation" in result.stdout


def test_wheel_validator_rejects_injected_repository_integration(tmp_path) -> None:
    wheel, _sdist = _build_distribution_artifacts(tmp_path)
    injected = tmp_path / "injected.whl"
    with zipfile.ZipFile(wheel) as source, zipfile.ZipFile(injected, "w") as target:
        for info in source.infolist():
            target.writestr(info, source.read(info.filename))
        target.writestr("skills/architect/SKILL.md", b"injected\n")

    with pytest.raises(DISTRIBUTION.DistributionError, match="repository integration"):
        DISTRIBUTION.validate_wheel(
            DISTRIBUTION.Artifact(injected, "wheel"), _distribution_source()
        )


def test_sdist_validator_rejects_injected_repository_integration(tmp_path) -> None:
    _wheel, sdist = _build_distribution_artifacts(tmp_path)
    injected = tmp_path / "injected.tar.gz"
    with tarfile.open(sdist, "r:gz") as source, tarfile.open(
        injected, "w:gz"
    ) as target:
        for member in source.getmembers():
            content = source.extractfile(member) if member.isfile() else None
            target.addfile(member, content)
        extra = tarfile.TarInfo(f"devlegate-{__version__}/.devlegate/project.md")
        payload = b"injected\n"
        extra.size = len(payload)
        target.addfile(extra, io.BytesIO(payload))

    with pytest.raises(DISTRIBUTION.DistributionError, match="repository integration"):
        DISTRIBUTION.validate_sdist(
            DISTRIBUTION.Artifact(injected, "sdist"), _distribution_source()
        )


def test_licensing_and_contribution_docs_cover_current_scopes() -> None:
    guide = (ROOT / "LICENSING.md").read_text()
    contributing = (ROOT / "CONTRIBUTING.md").read_text()
    dco = (ROOT / "DCO").read_text()
    for text in (guide, contributing):
        assert "EUPL-1.2" in text
        assert "CC0-1.0" in text
        assert "MIT" in text
    assert "30-second overview" in guide
    assert "documented external boundaries" in guide
    assert "Ordinary factual or operational" in guide
    assert "project and runtime output" in guide
    assert "Developer Certificate of Origin" in contributing
    assert "git commit -s" in contributing
    assert "Signed-off-by: Name <email>" in contributing
    assert "no CLA" in contributing
    assert "Developer Certificate of Origin\nVersion 1.1" in dco
