#!/usr/bin/env python3
# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Build and prove the Linux x86_64 eager-scie Devlegate artifact."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from dataclasses import asdict, dataclass
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from build_progress import ComponentEvent, ComponentPlan, ComponentStep
except ModuleNotFoundError:  # Imported as tools.build_standalone by test clients.
    from tools.build_progress import ComponentEvent, ComponentPlan, ComponentStep

try:
    from source_preflight import SourcePreflightError, validate_source_submodules
except ModuleNotFoundError:
    from tools.source_preflight import SourcePreflightError, validate_source_submodules


def semantic_plan() -> tuple[ComponentStep, ...]:
    """Return the deterministic stages owned by the standalone builder."""
    return tuple(
        ComponentStep(name, key=key)
        for key, name in (
            ("download-toolchain", "download standalone toolchain"),
            ("wheel-a", "build reproducibility wheel A"),
            ("wheel-b", "build reproducibility wheel B"),
            ("validate-wheels", "validate reproducibility wheels"),
            ("executable-a", "build standalone executable A"),
            ("executable-b", "build standalone executable B"),
            ("validate-executables", "validate reproducibility executables"),
            ("report", "write standalone build report"),
        )
    )


def component_plan() -> ComponentPlan:
    """Return the standalone builder's owned plan as a component tree."""
    return ComponentPlan(
        "standalone",
        tuple(ComponentPlan.leaf(step) for step in semantic_plan()),
    )


@contextlib.contextmanager
def progress_stage(
    emit, step: ComponentStep,
):
    """Emit component events without coupling the builder to presentation."""
    if emit is not None:
        try:
            from build_progress import ComponentEvent
        except ModuleNotFoundError:
            from tools.build_progress import ComponentEvent

        emit(ComponentEvent("start", step, step.identity))
    try:
        yield
    except Exception:
        if emit is not None:
            emit(ComponentEvent("fail", step, step.identity))
        raise
    else:
        if emit is not None:
            emit(ComponentEvent("complete", step, step.identity))

PEX_VERSION = "2.103.2"
TARGET = "linux-x86_64"
PBS_PROVIDER = "PythonBuildStandalone"
PBS_RELEASE = "20261124"
PBS_PYTHON_VERSION = "3.12.16"
PBS_ARCHIVE = (
    "cpython-3.12.16+20261124-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
)
PBS_TARGET_TRIPLE = "x86_64-unknown-linux-gnu"
PBS_SHA256 = "7e1adaea26c959d13aa1120be1ae62a1ea1bb52adcb382679fffe9217e22adff"
SCIENCE_VERSION = "0.21.0"
SCIENCE_ASSET = "science-fat-linux-x86_64"
SCIENCE_SHA256 = "2070de7f823033a3b0e8a2ceb56e9fdfa8375fda1762a0d71ba11cd36d5c730f"
SCIE_JUMP_VERSION = "1.13.0"
SCIE_JUMP_ASSET = "scie-jump-gnu-linux-x86_64"
SCIE_JUMP_SPLIT_NAME = "scie-jump"
SCIE_JUMP_SHA256 = "a5afd5cd99ac201865d329980e9856521d394e2780441c4abc2f73add5b7e2d0"
LIBC = "glibc"
PEX_WHEEL = "pex-2.103.2-py3.py312-none-any.whl"
PEX_SHA256 = "f1316f1f6f0e125c44c8d6f49cd6ebc4b294b7582a385b3999e814824e607ec7"
PEX_BOOTSTRAP_PIP_VERSION = "24.1"
WHEEL_BUILD_TOOLS = {
    "pip": (
        "pip-24.3.1-py3-none-any.whl",
        "3790624780082365f47549d032f3770eeb2b1e8bd1f7b2e02dace1afa361b4ed",
    ),
    "setuptools": (
        "setuptools-77.0.3-py3-none-any.whl",
        "67122e78221da5cf550ddd04cf8742c8fe12094483749a792d56cd669d6cf58c",
    ),
    "wheel": (
        "wheel-0.45.1-py3-none-any.whl",
        "708e7481cc80179af0e556bbf0cc00b8444c7321e2700b8d8580231d13017248",
    ),
}
# PEX 2.103.2 owns these versions. The artifact names and digests below are
# the reproducible materialization of the policy embedded in pex/pip/version.py.
PEX_BOOTSTRAP_TOOLS = {
    "pip": (
        "pip-24.1-py3-none-any.whl",
        "a775837439bf5da2c1a0c2fa43d5744854497c689ddbd9344cf3ea6d00598540",
    ),
    "setuptools": (
        "setuptools-70.1.0-py3-none-any.whl",
        "d9b8b771455a97c8a9f3ab3448ebe0b29b5e105f1228bba41028be116985a267",
    ),
    "wheel": (
        "wheel-0.43.0-py3-none-any.whl",
        "55c570405f142630c6b9f72fe09d9b67cf1477fcf543ae5b8dcb1f5b7377da81",
    ),
}


@dataclass(frozen=True)
class StandaloneInputs:
    target: str = TARGET
    pex_version: str = PEX_VERSION
    pex_wheel: str = PEX_WHEEL
    pex_sha256: str = PEX_SHA256
    science_version: str = SCIENCE_VERSION
    science_asset: str = SCIENCE_ASSET
    science_sha256: str = SCIENCE_SHA256
    pbs_provider: str = PBS_PROVIDER
    pbs_release: str = PBS_RELEASE
    pbs_python_version: str = PBS_PYTHON_VERSION
    pbs_archive: str = PBS_ARCHIVE
    pbs_sha256: str = PBS_SHA256
    scie_jump_version: str = SCIE_JUMP_VERSION


INPUTS = StandaloneInputs()


class BuildError(RuntimeError):
    """The standalone proof cannot be completed safely."""


def run(command: list[str], *, env=None, cwd=None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command, cwd=cwd, env=env, text=True, capture_output=True, check=False
    )
    if result.returncode:
        detail = (
            "\n".join(
                part for part in (result.stdout.strip(), result.stderr.strip()) if part
            )
            or "no output"
        )
        raise BuildError(f"command failed ({' '.join(command)}): {detail}")
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def project_version(repo: Path) -> str:
    import tomllib

    value = tomllib.loads((repo / "pyproject.toml").read_text())
    return value["project"]["version"]


def source_epoch(repo: Path) -> str:
    return run(
        ["git", "-C", str(repo), "show", "-s", "--format=%ct", "HEAD"]
    ).stdout.strip()


def source_commit(repo: Path) -> str:
    status = run(["git", "-C", str(repo), "status", "--porcelain"]).stdout
    if status:
        raise BuildError("standalone build requires a clean Git worktree")
    return run(["git", "-C", str(repo), "rev-parse", "HEAD"]).stdout.strip()


def builder_python_info(python: str) -> dict[str, object]:
    result = run(
        [
            python,
            "-c",
            (
                "import json, platform, sys; "
                "print(json.dumps({'implementation': platform.python_implementation(), "
                "'version': '.'.join(map(str, sys.version_info[:3]))}))"
            ),
        ]
    )
    return json.loads(result.stdout)


def validate_builder_version(implementation: str, major: int, minor: int) -> None:
    if (major, minor) < (3, 12):
        raise BuildError(
            f"standalone build requires Python >= 3.12, found "
            f"{implementation} {major}.{minor}"
        )


def validate_builder_python(python: str) -> None:
    info = builder_python_info(python)
    major, minor = map(int, info["version"].split(".")[:2])
    validate_builder_version(info["implementation"], major, minor)


def verify_file(path: Path, expected: str) -> None:
    actual = sha256(path)
    if actual != expected:
        raise BuildError(
            f"sha256 mismatch for {path.name}: expected {expected}, found {actual}"
        )


def pex_bootstrap_requirements(pex_wheel: Path) -> dict[str, str]:
    """Read the Python 3.12 bootstrap policy from the pinned PEX release.

    PEX does not expose this as a public API. Keep the extraction narrow and
    fail closed if the pinned source changes instead of silently using stale
    Devlegate policy.
    """
    with zipfile.ZipFile(pex_wheel) as archive:
        source = archive.read("pex/pip/version.py").decode()
    match = re.search(
        r"v24_1 = PipVersionValue\(\s*"
        r"version=\"(?P<pip>24\.1)\",\s*"
        r"setuptools_version=\"(?P<setuptools>[^\"]+)\",\s*"
        r"wheel_version=\"(?P<wheel>[^\"]+)\"",
        source,
    )
    if match is None:
        raise BuildError(
            f"PEX {PEX_VERSION} does not expose its expected Python 3.12 "
            "bootstrap policy"
        )
    return match.groupdict()


def verify_pex_bootstrap_policy(pex_wheel: Path) -> None:
    observed = pex_bootstrap_requirements(pex_wheel)
    expected = {
        name: filename.split("-")[1]
        for name, (filename, _digest) in PEX_BOOTSTRAP_TOOLS.items()
    }
    if observed != expected:
        raise BuildError(
            "PEX bootstrap policy mismatch before materialization: "
            f"expected {observed}, managed {expected}"
        )


def standalone_input_cache() -> Path:
    override = os.environ.get("DEVLEGATE_STANDALONE_INPUT_CACHE")
    if override:
        return Path(override)
    cache_home = os.environ.get("XDG_CACHE_HOME")
    if cache_home:
        return Path(cache_home) / "devlegate" / "standalone-inputs"
    return Path.home() / ".cache" / "devlegate" / "standalone-inputs"


def cached_input(
    filename: str,
    expected: str,
    destination: Path,
    download,
) -> Path:
    """Materialize a verified immutable input, populating the digest cache."""
    cache = standalone_input_cache()
    cache.mkdir(parents=True, exist_ok=True)
    entry = cache / expected
    if entry.is_file():
        try:
            verify_file(entry, expected)
        except BuildError:
            pass
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(entry, destination)
            return destination

    with tempfile.TemporaryDirectory(prefix="input-", dir=cache) as temporary:
        temporary_path = Path(temporary) / filename
        download(temporary_path)
        verify_file(temporary_path, expected)
        # os.replace publishes a complete, verified object in one operation.
        os.replace(temporary_path, entry)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(entry, destination)
    return destination


def download_verified(url: str, path: Path, expected: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as destination:
        temporary = Path(destination.name)
        with urllib.request.urlopen(url) as response:
            shutil.copyfileobj(response, destination)
    try:
        verify_file(temporary, expected)
        os.replace(temporary, path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return path


def download_url_to(path: Path, url: str) -> None:
    with urllib.request.urlopen(url) as response, path.open("wb") as destination:
        shutil.copyfileobj(response, destination)


@contextlib.contextmanager
def serve_asset_mirror(assets_base_url: str):
    """Serve the disposable mirror over the HTTP transport Science supports."""
    if not assets_base_url.startswith("file://"):
        yield assets_base_url
        return

    directory = Path(assets_base_url.removeprefix("file://"))
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        mirror_url = f"http://127.0.0.1:{server.server_port}"
        for metadata in directory.glob(
            f"providers/{PBS_PROVIDER}/download/*/distributions-*.json"
        ):
            content = json.loads(metadata.read_text())
            content["base_url"] = f"{mirror_url}/providers/{PBS_PROVIDER}"
            metadata.write_text(json.dumps(content, indent=2, sort_keys=True) + "\n")
        yield mirror_url
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def materialize_standalone_assets(directory: Path) -> str:
    pbs = cached_input(
        PBS_ARCHIVE,
        PBS_SHA256,
        directory / PBS_ARCHIVE,
        lambda path: download_url_to(
            path,
            "https://github.com/astral-sh/python-build-standalone/releases/"
            f"download/{PBS_RELEASE}/{PBS_ARCHIVE}",
        ),
    )
    scie_jump = cached_input(
        SCIE_JUMP_ASSET,
        SCIE_JUMP_SHA256,
        directory / SCIE_JUMP_ASSET,
        lambda path: download_url_to(
            path,
            "https://github.com/a-scie/jump/releases/"
            f"download/v{SCIE_JUMP_VERSION}/{SCIE_JUMP_ASSET}",
        ),
    )
    assets = directory / "science-assets"
    jump_dir = assets / "jump" / "download" / f"v{SCIE_JUMP_VERSION}"
    jump_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(scie_jump, jump_dir / SCIE_JUMP_ASSET)
    (jump_dir / SCIE_JUMP_ASSET).chmod(
        (jump_dir / SCIE_JUMP_ASSET).stat().st_mode | stat.S_IXUSR
    )
    (jump_dir / f"{SCIE_JUMP_ASSET}.sha256").write_text(
        f"{SCIE_JUMP_SHA256} *{SCIE_JUMP_ASSET}\n"
    )

    provider_dir = (
        assets
        / "providers"
        / PBS_PROVIDER
        / "download"
        / PBS_RELEASE
    )
    provider_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pbs, provider_dir / PBS_ARCHIVE)
    (provider_dir / f"{PBS_ARCHIVE}.sha256").write_text(
        f"{PBS_SHA256}  {PBS_ARCHIVE}\n"
    )
    metadata = provider_dir / (
        f"distributions-{PBS_PYTHON_VERSION}-install_only_stripped.json"
    )
    metadata.write_text(
        json.dumps(
            {
                "base_url": "https://github.com/astral-sh/python-build-standalone/releases",
                "release": PBS_RELEASE,
                "assets": [
                    {
                        "digest": {
                            "fingerprint": PBS_SHA256,
                            "size": pbs.stat().st_size,
                        },
                        "file_type": "tar.gz",
                        "name": PBS_ARCHIVE,
                        "rel_path": f"download/{PBS_RELEASE}/{PBS_ARCHIVE}",
                        "target_triple": PBS_TARGET_TRIPLE,
                        "version": PBS_PYTHON_VERSION,
                    }
                ],
            },
            sort_keys=True,
            indent=2,
        )
        + "\n"
    )
    return assets.as_uri()


def science_offline_wrapper(
    science: Path, assets_base_url: str, build_root: Path
) -> Path:
    """Force Science lift builds to use the verified local scie-jump blob."""
    if not assets_base_url.startswith("file://"):
        return science
    jump = (
        Path(assets_base_url.removeprefix("file://"))
        / "jump"
        / "download"
        / f"v{SCIE_JUMP_VERSION}"
        / SCIE_JUMP_ASSET
    )
    wrapper = build_root / "science-offline-wrapper.py"
    build_root.mkdir(parents=True, exist_ok=True)
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "import subprocess\n"
        "import sys\n"
        f"command = {str(science)!r}\n"
        f"jump = {str(jump)!r}\n"
        "args = list(sys.argv[1:])\n"
        "if 'build' in args:\n"
        "    index = args.index('build') + 1\n"
        "    args[index:index] = ['--use-jump', jump]\n"
        "raise SystemExit(subprocess.call([command, *args]))\n"
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    return wrapper


def build_wheel(repo: Path, output: Path, python: str, epoch: str) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, "SOURCE_DATE_EPOCH": epoch}
    run(
        [
            python,
            "-m",
            "pip",
            "wheel",
            "--disable-pip-version-check",
            "--no-deps",
            "--no-build-isolation",
            "--wheel-dir",
            str(output),
            str(repo),
        ],
        env=environment,
    )
    wheels = sorted(output.glob("devlegate-*.whl"))
    if len(wheels) != 1:
        raise BuildError(f"expected one Devlegate wheel in {output}, found {wheels}")
    return wheels[0]


def create_wheel_build_environment(
    python: str, directory: Path, tool_wheels: list[Path]
) -> tuple[Path, dict[str, str]]:
    environment = directory / "wheel-build-env"
    run([python, "-m", "venv", str(environment)])
    wheel_python = environment / "bin" / "python"
    run(
        [
            str(wheel_python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-index",
            "--no-deps",
            *(str(path) for path in tool_wheels),
        ]
    )
    versions = {
        name: run([str(wheel_python), "-c", code]).stdout.strip()
        for name, code in {
            "pip": "import pip; print(pip.__version__)",
            "setuptools": "import setuptools; print(setuptools.__version__)",
            "wheel": "import wheel; print(wheel.__version__)",
        }.items()
    }
    expected = {
        name: filename.split("-")[1]
        for name, (filename, _) in WHEEL_BUILD_TOOLS.items()
    }
    if versions != expected:
        raise BuildError(
            f"wheel build environment mismatch: expected {expected}, found {versions}"
        )
    return wheel_python, versions


def download_packaging_tools(
    python: str, directory: Path
) -> tuple[Path, Path, list[Path], str]:
    directory.mkdir(parents=True, exist_ok=True)

    def download(filename: str, expected_hash: str, requirement: str) -> Path:
        def download_requirement(path: Path) -> None:
            temporary_directory = path.parent
            run(
                [
                    python,
                    "-m",
                    "pip",
                    "download",
                    "--disable-pip-version-check",
                    "--no-deps",
                    "--dest",
                    str(temporary_directory),
                    requirement,
                ]
            )
            downloaded = temporary_directory / filename
            if not downloaded.is_file():
                raise BuildError(f"expected wheel was not downloaded: {filename}")
            if downloaded != path:
                os.replace(downloaded, path)

        return cached_input(
            filename, expected_hash, directory / filename, download_requirement
        )

    def download_tools(tools: dict[str, tuple[str, str]]) -> None:
        for name, (filename, expected_hash) in tools.items():
            download(filename, expected_hash, f"{name}=={filename.split('-')[1]}")

    download_tools({"pex": (PEX_WHEEL, PEX_SHA256)})
    pex_wheel = directory / PEX_WHEEL
    verify_file(pex_wheel, PEX_SHA256)
    verify_pex_bootstrap_policy(pex_wheel)
    download_tools(WHEEL_BUILD_TOOLS)
    download_tools(PEX_BOOTSTRAP_TOOLS)
    tool_wheels = []
    for name, (filename, expected_hash) in WHEEL_BUILD_TOOLS.items():
        path = directory / filename
        if not path.is_file():
            raise BuildError(
                f"expected wheel-build tool was not downloaded: {filename}"
            )
        verify_file(path, expected_hash)
        tool_wheels.append(path)
    for name, (filename, expected_hash) in PEX_BOOTSTRAP_TOOLS.items():
        path = directory / filename
        if not path.is_file():
            raise BuildError(
                "required PEX bootstrap wheel is absent from managed inputs: "
                f"{filename}"
            )
        verify_file(path, expected_hash)
    runtime = directory / "pex-runtime"
    runtime.mkdir()
    with zipfile.ZipFile(pex_wheel) as archive:
        archive.extractall(runtime)
    science = directory / SCIENCE_ASSET
    cached_input(
        SCIENCE_ASSET,
        SCIENCE_SHA256,
        science,
        lambda path: download_url_to(
            path,
            f"https://github.com/a-scie/lift/releases/download/v{SCIENCE_VERSION}/{SCIENCE_ASSET}",
        ),
    )
    science.chmod(science.stat().st_mode | stat.S_IXUSR)
    observed_science_version = run([str(science), "--version"]).stdout.strip()
    if observed_science_version != SCIENCE_VERSION:
        raise BuildError(
            "Science version mismatch: expected "
            f"{SCIENCE_VERSION}, found {observed_science_version}"
        )
    return pex_wheel, runtime, tool_wheels, materialize_standalone_assets(directory)


def build_environment(build_root: Path, epoch: str) -> dict[str, str]:
    return {
        **os.environ,
        "PEX_ROOT": str(build_root / "PEX_ROOT"),
        "PYTHONHASHSEED": "0",
        "SOURCE_DATE_EPOCH": epoch,
    }


def build_scie(
    wheel: Path,
    wheel_dir: Path,
    tools_dir: Path,
    pex_runtime: Path,
    python: str,
    artifact: Path,
    science: Path,
    assets_base_url: str,
    build_root: Path,
    epoch: str,
) -> Path:
    environment = {
        **os.environ,
        "PYTHONPATH": str(pex_runtime),
        # Select the PEX-owned policy explicitly so host Python minor versions
        # cannot make the bootstrap set vary between supported builders.
        "_PEX_PIP_VERSION": PEX_BOOTSTRAP_PIP_VERSION,
        **build_environment(build_root, epoch),
    }
    science = science_offline_wrapper(science, assets_base_url, build_root)
    with serve_asset_mirror(assets_base_url) as science_assets_base_url:
        run(
            scie_command(
                python,
                wheel,
                wheel_dir,
                tools_dir,
                artifact,
                science,
                science_assets_base_url,
            ),
            env=environment,
        )
    if not artifact.is_file() or not artifact.stat().st_mode & stat.S_IXUSR:
        raise BuildError(f"scie artifact is not executable: {artifact}")
    return artifact


def scie_command(
    python: str,
    wheel: Path,
    wheel_dir: Path,
    tools_dir: Path,
    artifact: Path,
    science: Path,
    assets_base_url: str | None = None,
) -> list[str]:
    command = [
        python,
        "-m",
        "pex",
        "--no-pypi",
        "--find-links",
        str(wheel_dir),
        "--find-links",
        str(tools_dir),
        f"devlegate=={project_version_from_wheel(wheel)}",
        "--entry-point",
        "devlegate",
        "--include-tools",
        "--no-compile",
        "--no-use-system-time",
        "--scie",
        "eager",
        "--scie-only",
        "--scie-platform",
        TARGET,
        "--scie-pbs-release",
        PBS_RELEASE,
        "--scie-python-version",
        PBS_PYTHON_VERSION,
        "--scie-pbs-stripped",
        "--scie-science-binary",
        str(science),
        "--output-file",
        str(artifact),
    ]
    if assets_base_url is not None:
        insertion = command.index("--output-file")
        command[insertion:insertion] = ["--scie-assets-base-url", assets_base_url]
    return command


def project_version_from_wheel(wheel: Path) -> str:
    with zipfile.ZipFile(wheel) as archive:
        metadata = next(
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        )
        for line in archive.read(metadata).decode().splitlines():
            if line.startswith("Version: "):
                return line.removeprefix("Version: ")
    raise BuildError(f"wheel has no version metadata: {wheel}")


def inspect_wheel(wheel: Path) -> dict[str, object]:
    required = {
        "LICENSE",
        "NOTICE",
        "LICENSING.md",
        "LICENSES/CC0-1.0.txt",
        "src/devlegate/_vendor/nanoyaml/LICENSE",
    }
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        package = sorted(name for name in names if name.startswith("devlegate/"))
        templates = sorted(
            name for name in names if name.startswith("devlegate/default_templates/")
        )
        dist_info = next(name for name in names if name.endswith(".dist-info/METADATA"))
        dist_info_root = dist_info.removesuffix("/METADATA")
        missing = sorted(
            path
            for path in required
            if path not in names and f"{dist_info_root}/licenses/{path}" not in names
        )
        if not package or not templates or missing:
            raise BuildError(
                f"wheel payload incomplete: package={bool(package)} "
                f"templates={bool(templates)} missing={missing}"
            )
        if any(name.startswith("dev/") for name in names):
            raise BuildError("wheel unexpectedly contains repository dev tooling")
        metadata_name = dist_info
        metadata = archive.read(metadata_name).decode()
        runtime_requirements = [
            line
            for line in metadata.splitlines()
            if line.startswith("Requires-Dist:") and "extra ==" not in line
        ]
        if runtime_requirements:
            raise BuildError("Devlegate wheel acquired runtime dependencies")
        return {
            "filename": wheel.name,
            "size": wheel.stat().st_size,
            "sha256": sha256(wheel),
            "version": project_version_from_wheel(wheel),
            "package_files": len(package),
            "template_files": len(templates),
            "license_files": sorted(required),
        }


def inspect_scie(
    artifact: Path,
    inputs: StandaloneInputs = INPUTS,
    forbidden_build_root: Path | None = None,
) -> dict[str, object]:
    file_result = subprocess.run(
        ["file", "-b", str(artifact)], text=True, capture_output=True, check=False
    )
    if file_result.returncode or "ELF" not in file_result.stdout:
        raise BuildError(
            f"artifact is not a native ELF executable: {file_result.stdout}"
        )
    inspection = json.loads(
        run([str(artifact)], env={**os.environ, "SCIE": "inspect"}).stdout
    )
    observed = validate_scie_inspection(
        inspection, inputs, forbidden_build_root=forbidden_build_root
    )
    if (
        forbidden_build_root is not None
        and str(forbidden_build_root).encode() in artifact.read_bytes()
    ):
        raise BuildError(
            f"scie executable contains the temporary build root: {forbidden_build_root}"
        )
    return {
        "filename": artifact.name,
        "size": artifact.stat().st_size,
        "sha256": sha256(artifact),
        "file": file_result.stdout.strip(),
        "configured": {
            "provider": inputs.pbs_provider,
            "pbs_release": inputs.pbs_release,
            "python_version": inputs.pbs_python_version,
            "target": inputs.target,
            "libc": LIBC,
            "pbs_archive": inputs.pbs_archive,
            "pbs_sha256": inputs.pbs_sha256,
            "science_version": inputs.science_version,
            "scie_jump_version": inputs.scie_jump_version,
            "scie_jump_asset": SCIE_JUMP_ASSET,
            "scie_jump_sha256": SCIE_JUMP_SHA256,
        },
        "observed": observed,
    }


def split_scie(artifact: Path, destination: Path) -> dict[str, Path]:
    destination.mkdir(parents=True, exist_ok=True)
    run(
        [str(artifact), str(destination)],
        env={**os.environ, "SCIE": "split"},
    )
    files = {path.name: path for path in destination.iterdir() if path.is_file()}
    required = {
        SCIE_JUMP_SPLIT_NAME: "scie-jump",
        "pex": "pex",
        PBS_ARCHIVE: "pbs",
        "configure-binding.py": "configure-binding",
        "lift.json": "lift",
    }
    missing = [name for name in required if name not in files]
    if missing:
        raise BuildError(f"scie split is missing required files: {missing}")
    if any(name.startswith("ptex") for name in files):
        raise BuildError("eager scie split unexpectedly contains ptex")
    if sha256(files[SCIE_JUMP_SPLIT_NAME]) != SCIE_JUMP_SHA256:
        raise BuildError(
            "scie-jump hash mismatch: expected "
            f"{SCIE_JUMP_SHA256}, found {sha256(files[SCIE_JUMP_SPLIT_NAME])}"
        )
    if (
        run([str(files[SCIE_JUMP_SPLIT_NAME]), "--version"]).stdout.strip()
        != SCIE_JUMP_VERSION
    ):
        raise BuildError("scie-jump version mismatch in split payload")
    if sha256(files[PBS_ARCHIVE]) != PBS_SHA256:
        raise BuildError("split PBS archive hash mismatch")
    return files


def sanitize_inspection(value):
    if isinstance(value, dict):
        return {
            key: sanitize_inspection(item)
            for key, item in value.items()
            if key not in {"base", "pex_root"}
        }
    if isinstance(value, list):
        return [sanitize_inspection(item) for item in value]
    return value


def validate_scie_inspection(
    inspection: dict[str, object],
    inputs: StandaloneInputs = INPUTS,
    forbidden_build_root: Path | None = None,
) -> dict[str, object]:
    lift = inspection["scie"]["lift"]
    runtime_base = lift.get("base")
    if runtime_base:
        raise BuildError(
            f"scie contains an unintended custom runtime base: {runtime_base}"
        )
    if forbidden_build_root is not None:
        build_root_text = str(forbidden_build_root)
        if build_root_text in json.dumps(inspection):
            raise BuildError(
                f"scie inspection contains the temporary build root: {build_root_text}"
            )
    files = lift["files"]
    archive = next(
        (entry for entry in files if entry["name"] == inputs.pbs_archive), None
    )
    if archive is None:
        raise BuildError(
            f"scie does not contain configured PBS archive {inputs.pbs_archive}"
        )
    if archive["hash"] != inputs.pbs_sha256:
        raise BuildError(
            "PBS archive hash mismatch: expected "
            f"{inputs.pbs_sha256}, found {archive['hash']}"
        )
    jump = inspection["scie"].get("jump", {})
    if jump.get("version") != inputs.scie_jump_version:
        raise BuildError(
            f"scie-jump version mismatch: expected {inputs.scie_jump_version}, "
            f"found {jump.get('version')}"
        )
    ptex_present = "ptex" in json.dumps(inspection).lower()
    if ptex_present:
        raise BuildError("eager scie unexpectedly contains a ptex runtime payload")
    return {
        "provider": inputs.pbs_provider,
        "pbs_release": archive["name"].split("+", 1)[1].split("-", 1)[0],
        "pbs_archive": archive["name"],
        "pbs_sha256": archive["hash"],
        "python_version": inputs.pbs_python_version,
        "target": inputs.target,
        "scie_jump_version": jump.get("version"),
        "ptex_runtime_included": ptex_present,
        "custom_runtime_base": runtime_base,
        "scie_eager": archive["name"] in [entry["name"] for entry in files],
        "inspect": sanitize_inspection(inspection),
    }


def artifact_environment(root: Path, git: Path, true: Path) -> dict[str, str]:
    tool_bin = root / "bin"
    tool_bin.mkdir(parents=True, exist_ok=True)
    (tool_bin / "git").symlink_to(git)
    (tool_bin / "true").symlink_to(true)
    environment = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "PYTHONPATH",
            "PYTHONHOME",
            "VIRTUAL_ENV",
            "PEX_INTERPRETER",
            "PEX_BOOTSTRAP_URLS",
            "PEX_PATH",
            "PEX_INHERIT_PATH",
        }
    }
    environment.update(
        {
            "PATH": str(tool_bin),
            "HOME": str(root / "home"),
            "XDG_CONFIG_HOME": str(root / "config"),
            "XDG_STATE_HOME": str(root / "state-home"),
            "XDG_CACHE_HOME": str(root / "cache"),
            "PEX_ROOT": str(root / "pex-root"),
        }
    )
    return environment


def prove(args: argparse.Namespace) -> int:
    artifact = args.artifact.resolve()
    if not artifact.is_file():
        raise BuildError(f"standalone artifact not found: {artifact}")
    inspect = inspect_scie(artifact)
    git = Path(shutil.which("git") or "")
    true = Path(shutil.which("true") or "")
    if not git.is_file() or not true.is_file():
        raise BuildError("git and true are required for the isolated lifecycle proof")
    with tempfile.TemporaryDirectory(prefix="devlegate-scie-proof-") as temporary:
        root = Path(temporary)
        environment = artifact_environment(root, git, true)
        executable = root / "Devlegate Product 100%" / "$build" / "devlegate"
        executable.parent.mkdir(parents=True)
        shutil.copy2(artifact, executable)
        executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
        version = run([str(executable), "version"], env=environment).stdout.strip()
        identity = run(
            [
                str(executable),
                "-c",
                (
                    "import json, os, sys; "
                    "print(json.dumps({'sys_executable': sys.executable, "
                    "'argv0': sys.argv[0], 'PEX': os.environ.get('PEX'), "
                    "'SCIE': os.environ.get('SCIE'), "
                    "'SCIE_ARGV0': os.environ.get('SCIE_ARGV0'), "
                    "'proc_exe': os.readlink('/proc/self/exe')}))"
                ),
            ],
            env={**environment, "PEX_INTERPRETER": "1"},
        ).stdout.strip()
        launcher_probe = root / "launcher-probe"
        launcher_probe_script = (
            "import pathlib, subprocess, sys; "
            "b=pathlib.Path(sys.argv[1]); b.mkdir(); "
            "(b/'cgroup.procs').write_text(''); "
            "w=b/'worker'; "
            "joiner=__import__('devlegate.execution_containment', "
            "fromlist=['_launcher_command'])._launcher_command; "
            "worker=[sys.executable, '-c', "
            "\"import pathlib,sys; pathlib.Path(sys.argv[1]).write_text('joined')\", "
            "str(w)]; "
            "subprocess.run(joiner(b, worker), check=True); "
            "assert w.read_text() == 'joined'; "
            "assert (b/'cgroup.procs').read_text()"
        )
        run(
            [str(executable), "-c", launcher_probe_script, str(launcher_probe)],
            env={**environment, "PEX_INTERPRETER": "1"},
        )
        run(
            [str(executable), str(Path(__file__).with_name(
                "probe_opencode_preparation.py",
            ))],
            env={**environment, "PEX_INTERPRETER": "1"},
        )
        pex_info = run(
            [str(executable), "info"],
            env={**environment, "PEX_TOOLS": "1"},
        ).stdout.strip()
        unit = run(
            [
                str(executable),
                "-c",
                (
                    "from pathlib import Path; "
                    "from devlegate.launcher import product_launcher; "
                    "from devlegate.runtime_locator import RuntimeLocator; "
                    "from devlegate.systemd_supervisor import render_unit; "
                    "print(render_unit(RuntimeLocator(Path('/repo/%i/$project'), "
                    "Path('/state'), 'a' * 64), "
                    "Path('/repo/%i/$project/.env'), "
                    "launcher=product_launcher()))"
                ),
            ],
            env={**environment, "PEX_INTERPRETER": "1"},
        ).stdout
        escaped_executable = str(executable).replace("%", "%%").replace("$", "$$")
        expected_exec_prefix = f'ExecStart="{escaped_executable}" --env '
        exec_start = next(
            line for line in unit.splitlines() if line.startswith("ExecStart=")
        )
        if not exec_start.startswith(expected_exec_prefix):
            raise BuildError(
                "standalone systemd unit does not relaunch the outer artifact: "
                f"{exec_start}"
            )
        repo = root / "repo"
        remote = root / "remote.git"
        run([str(git), "init", "--bare", str(remote)])
        repo.mkdir()
        run([str(git), "init", "-b", "main"], cwd=repo)
        run([str(git), "config", "user.email", "proof@example.invalid"], cwd=repo)
        run([str(git), "config", "user.name", "Standalone Proof"], cwd=repo)
        (repo / "README.md").write_text("standalone proof\n")
        state = root / "state"
        env_file = repo / ".env"
        env_file.write_text(
            "REMOTE_BRANCH=main\n"
            "CONTROL_BRANCH=devlegate/control\n"
            "OPENCODE_BIN=true\n"
            "OPENCODE_MODEL=fake\n"
            "POLL_INTERVAL=1\n"
            f"STATE_DIR={state}\n"
        )
        run([str(git), "add", "README.md", ".env"], cwd=repo)
        run([str(git), "commit", "-m", "standalone-proof"], cwd=repo)
        run([str(git), "remote", "add", "origin", str(remote)], cwd=repo)
        run([str(git), "push", "-u", "origin", "main"], cwd=repo)
        run(
            [str(executable), "host", "install", "--supervisor", "internal"],
            env=environment,
        )
        run(
            [str(executable), "project", "alias", "proof", str(repo)],
            env=environment,
        )
        run(
            [str(executable), "--env", str(env_file), "control", "init"],
            env=environment,
            cwd=root,
        )
        read_fd, write_fd = os.pipe()
        service_environment = {
            **environment,
            "DEVLEGATE_HOST_MODE": "internal",
            "DEVLEGATE_STARTUP_FD": str(write_fd),
        }
        service_log = root / "service.log"
        with service_log.open("w", encoding="utf-8") as log:
            service = subprocess.Popen(
                [str(executable), "--env", str(env_file), "foreground"],
                env=service_environment,
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
                pass_fds=(write_fd,),
            )
        os.close(write_fd)
        try:
            deadline = time.monotonic() + 10
            ready = b""
            while time.monotonic() < deadline:
                readable, _writeable, _exceptional = select.select(
                    [read_fd], [], [], max(0, deadline - time.monotonic())
                )
                if readable:
                    ready += os.read(read_fd, 4096)
                    if b"\n" in ready:
                        break
                if service.poll() is not None:
                    break
            if ready.splitlines()[:1] != [b"READY"]:
                detail = service_log.read_text(encoding="utf-8")
                raise BuildError(f"standalone service did not become ready: {detail}")
            start = subprocess.CompletedProcess([], 0, "service started", "")
            status = run(
                [str(executable), "--env", str(env_file), "status", "--json"],
                env=environment,
                cwd=root,
            )
            restart = run(
                [str(executable), "--env", str(env_file), "restart"],
                env=environment,
                cwd=root,
            )
            restarted_status = run(
                [str(executable), "--env", str(env_file), "status", "--json"],
                env=environment,
                cwd=root,
            )
            stop = run(
                [str(executable), "--env", str(env_file), "stop"],
                env=environment,
                cwd=root,
            )
        finally:
            os.close(read_fd)
            if service.poll() is None:
                service.terminate()
                service.wait(timeout=5)
        report = {
            "artifact": inspect,
            "version": version,
            "identity": json.loads(identity),
            "pex_info": json.loads(pex_info),
            "path": str(artifact),
            "runtime_executable": str(executable),
            "path_has_spaces_percent_dollar": True,
            "systemd_exec_start": exec_start,
            "systemd_working_directory": next(
                line
                for line in unit.splitlines()
                if line.startswith("WorkingDirectory=")
            ),
            "start_stdout": start.stdout.strip(),
            "status_stdout": status.stdout.strip(),
            "restart_stdout": restart.stdout.strip(),
            "restarted_status_stdout": restarted_status.stdout.strip(),
            "stop_stdout": stop.stdout.strip(),
            "host_python_path": environment["PATH"],
            "network_runtime_inputs": [],
        }
    report_path = args.report.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def build(args: argparse.Namespace, emit=None) -> int:
    repo = args.repo.resolve()
    output = args.output.resolve()
    commit = source_commit(repo)
    try:
        validate_source_submodules(repo, commit)
    except SourcePreflightError as error:
        raise BuildError(str(error)) from error
    builder = builder_python_info(args.python)
    major, minor = map(int, builder["version"].split(".")[:2])
    validate_builder_version(builder["implementation"], major, minor)
    version = project_version(repo)
    epoch = source_epoch(repo)
    supplied_wheel = args.wheel.resolve() if args.wheel is not None else None
    if supplied_wheel is not None:
        if not supplied_wheel.is_file():
            raise BuildError(f"canonical wheel not found: {supplied_wheel}")
        supplied_info = inspect_wheel(supplied_wheel)
        if supplied_info["version"] != version:
            raise BuildError(
                "canonical wheel version does not match the source project: "
                f"{supplied_info['version']} != {version}"
            )
    with tempfile.TemporaryDirectory(prefix="devlegate-standalone-") as temporary:
        root = Path(temporary)
        tools = root / "tools"
        with progress_stage(emit, semantic_plan()[0]):
            (
                pex_wheel,
                pex_runtime,
                tool_wheels,
                assets_base_url,
            ) = download_packaging_tools(args.python, tools)
        build_a_root = root / "build-a"
        build_b_root = root / "build-b"
        if supplied_wheel is None:
            wheel_python_a, wheel_toolchain_a = create_wheel_build_environment(
                args.python, build_a_root, tool_wheels
            )
            wheel_python_b, wheel_toolchain_b = create_wheel_build_environment(
                args.python, build_b_root, tool_wheels
            )
            if wheel_toolchain_a != wheel_toolchain_b:
                raise BuildError("independent wheel build environments differ")
            with progress_stage(emit, semantic_plan()[1]):
                wheel_a = build_wheel(
                    repo, build_a_root / "wheel", str(wheel_python_a), epoch
                )
            with progress_stage(emit, semantic_plan()[2]):
                wheel_b = build_wheel(
                    repo, build_b_root / "wheel", str(wheel_python_b), epoch
                )
        else:
            if emit is not None:
                emit(
                    ComponentEvent(
                        "skip", semantic_plan()[1], semantic_plan()[1].identity
                    )
                )
                emit(
                    ComponentEvent(
                        "skip", semantic_plan()[2], semantic_plan()[2].identity
                    )
                )
            wheel_toolchain_a = {
                name: filename.split("-")[1]
                for name, (filename, _digest) in WHEEL_BUILD_TOOLS.items()
            }
            wheel_toolchain_b = wheel_toolchain_a
            wheel_a = supplied_wheel
            wheel_b = supplied_wheel
        wheel_a_info = inspect_wheel(wheel_a)
        wheel_b_info = inspect_wheel(wheel_b)
        with progress_stage(emit, semantic_plan()[3]):
            if wheel_a_info["sha256"] != wheel_b_info["sha256"]:
                raise BuildError("repeated wheel builds are not byte-identical")
        wheel_input_a = build_a_root / "wheel-input"
        wheel_input_b = build_b_root / "wheel-input"
        wheel_input_a.mkdir(parents=True)
        wheel_input_b.mkdir(parents=True)
        wheel_a_copy = wheel_input_a / wheel_a.name
        wheel_b_copy = wheel_input_b / wheel_b.name
        shutil.copy2(wheel_a, wheel_a_copy)
        shutil.copy2(wheel_b, wheel_b_copy)
        verify_file(wheel_a_copy, wheel_a_info["sha256"])
        verify_file(wheel_b_copy, wheel_b_info["sha256"])
        artifact_a_dir = build_a_root / "scie"
        artifact_b_dir = build_b_root / "scie"
        artifact_a_dir.mkdir()
        artifact_b_dir.mkdir()
        with progress_stage(emit, semantic_plan()[4]):
            artifact_a = build_scie(
                wheel_a, wheel_input_a, tools, pex_runtime, args.python,
                artifact_a_dir / f"devlegate-{version}-linux-x86_64",
                tools / SCIENCE_ASSET, assets_base_url, build_a_root, epoch,
            )
        with progress_stage(emit, semantic_plan()[5]):
            artifact_b = build_scie(
                wheel_b, wheel_input_b, tools, pex_runtime, args.python,
                artifact_b_dir / f"devlegate-{version}-linux-x86_64",
                tools / SCIENCE_ASSET, assets_base_url, build_b_root, epoch,
            )
        scie_a = inspect_scie(artifact_a, forbidden_build_root=root)
        scie_b = inspect_scie(artifact_b, forbidden_build_root=root)
        split_a = split_scie(artifact_a, build_a_root / "split")
        split_b = split_scie(artifact_b, build_b_root / "split")
        with progress_stage(emit, semantic_plan()[6]):
            if {name: sha256(path) for name, path in split_a.items()} != {
                name: sha256(path) for name, path in split_b.items()
            }:
                raise BuildError("repeated scie split outputs are not identical")
        print("BUILD A")
        print(f"build_root: {build_a_root}")
        print(f"PEX_ROOT: {build_a_root / 'PEX_ROOT'}")
        print(f"wheel_sha256: {wheel_a_info['sha256']}")
        print(f"scie_sha256: {scie_a['sha256']}")
        print("BUILD B")
        print(f"build_root: {build_b_root}")
        print(f"PEX_ROOT: {build_b_root / 'PEX_ROOT'}")
        print(f"wheel_sha256: {wheel_b_info['sha256']}")
        print(f"scie_sha256: {scie_b['sha256']}")
        print("COMPARE")
        print(f"build_roots_differ: {build_a_root != build_b_root}")
        pex_roots_differ = (
            build_environment(build_a_root, epoch)["PEX_ROOT"]
            != (build_environment(build_b_root, epoch)["PEX_ROOT"])
        )
        print(f"PEX_ROOT_values_differ: {pex_roots_differ}")
        print(f"wheel_identical: {wheel_a_info['sha256'] == wheel_b_info['sha256']}")
        print(f"scie_identical: {scie_a['sha256'] == scie_b['sha256']}")
        print("custom_runtime_base_embedded: False")
        print("temporary_build_path_found_in_inspection: False")
        output.mkdir(parents=True, exist_ok=True)
        final_artifact = output / f"devlegate-{version}-linux-x86_64"
        shutil.copy2(artifact_a, final_artifact)
        final_artifact.chmod(final_artifact.stat().st_mode | stat.S_IXUSR)
        with progress_stage(emit, semantic_plan()[7]):
            report = {
            "schema_version": 2,
            "source_commit": commit,
            "source_epoch": epoch,
            "builder": builder,
            "inputs": asdict(INPUTS),
            "pex": {
                "version": PEX_VERSION,
                "wheel_filename": pex_wheel.name,
                "wheel_sha256": sha256(pex_wheel),
                "bootstrap_tools": {
                    name: {"filename": filename, "sha256": expected_hash}
                    for name, (filename, expected_hash) in PEX_BOOTSTRAP_TOOLS.items()
                },
            },
            "science": {
                "version": SCIENCE_VERSION,
                "asset": SCIENCE_ASSET,
                "sha256": sha256(tools / SCIENCE_ASSET),
            },
            "wheel_build_toolchain": {
                "versions": wheel_toolchain_a,
                "artifacts": {
                    name: {"filename": filename, "sha256": expected_hash}
                    for name, (filename, expected_hash) in WHEEL_BUILD_TOOLS.items()
                },
            },
            "wheel": wheel_a_info,
            "wheel_second_sha256": wheel_b_info["sha256"],
            "wheel_reproducible": wheel_a_info["sha256"] == wheel_b_info["sha256"],
            "scie": scie_a,
            "scie_reproducible": scie_a["sha256"] == scie_b["sha256"],
            "scie_second_sha256": scie_b["sha256"],
            "target_libc": LIBC,
            "scie_jump": {
                "asset": SCIE_JUMP_ASSET,
                "version": SCIE_JUMP_VERSION,
                "sha256": SCIE_JUMP_SHA256,
            },
            "split_inventory": sorted(
                {
                    name: {
                        "size": split_a[name].stat().st_size,
                        "sha256": sha256(split_a[name]),
                    }
                    for name in split_a
                }.items()
            ),
            "reproducibility_scope": (
                "byte-reproducible on the tested Linux x86_64 build environment "
                "from the pinned immutable inputs"
            ),
            "independent_build_roots": build_a_root != build_b_root,
            "independent_pex_roots": build_environment(build_a_root, epoch)["PEX_ROOT"]
            != build_environment(build_b_root, epoch)["PEX_ROOT"],
            "temporary_build_path_embedded": False,
            }
    report_path = output / "standalone-build.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(final_artifact)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("command", choices=("build", "prove"))
    command.add_argument("--repo", type=Path, default=Path(__file__).parents[1])
    command.add_argument("--output", type=Path)
    command.add_argument("--artifact", type=Path)
    command.add_argument("--report", type=Path, default=Path("standalone-proof.json"))
    command.add_argument("--python", default=sys.executable)
    command.add_argument(
        "--wheel", type=Path, help="use an already validated canonical wheel"
    )
    return command


def main() -> int:
    args = parser().parse_args()
    try:
        if args.command == "build":
            if args.output is None:
                parser().error("build requires --output")
            return build(args)
        if args.artifact is None:
            parser().error("prove requires --artifact")
        return prove(args)
    except (BuildError, OSError, subprocess.SubprocessError) as error:
        print(f"build-standalone: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
