---
"type": "devlegate.ticket"
"title": "Make the source-tree development helper usable with or without a local virtual environment"
---

## Milestone

Devlegate 0.5.8 — small independent development-tooling simplification. No runtime, managed-project environment lifecycle or distribution redesign.

## Goal

Developers and agents with suitable system Python development tools must be able to use the normal ./dev commands directly on the current checkout without creating .venv or installing Devlegate globally. Developers without these tools retain the existing explicit ./dev setup workflow and CI remains supported.

## Context

Current dev unconditionally selects .venv/bin/python and .venv/bin/devlegate; require_venv prevents test, test-parallel, lint, coverage, run and package without a local environment. pyproject.toml requires Python >=3.12, has no runtime dependencies, declares the existing dev extra (build, coverage, pytest, pytest-xdist, ruff, setuptools), and configures pytest pythonpath = ["src"]. src/devlegate/__main__.py already supports python -m devlegate. Repeated self-hosted workspaces lose ignored development environments under the current lifecycle; the curator has installed the development tools via the host package manager. Do not solve this by adding environment management to the orchestrator. Baseline a4674ab36b94029c239fb5bc94284ad59f044b16; recheck admitted source.

## Required behavior

- Keep ./dev setup as the explicit existing opt-in to a repository-local virtual environment, including existing safe pinned submodule synchronization before environment creation/install, PYTHON_BIN selection for setup and editable dev installation. Expose that same submodule synchronization independently (e.g. ./dev sync), without creating or changing an environment or installing Python packages. Reuse tools/setup_submodules.py; preserve existing dirty/unpublished/staged/failed-fetch refusal and full-source archive behavior.
- For ordinary development commands use the valid repository-local .venv interpreter if present, otherwise the available system Python (default python3); support explicit PYTHON_BIN selection with clearly documented precedence, preserving its existing setup meaning. One interpreter selection path, no new configuration file or dependency manager. A broken or explicitly selected unusable interpreter must have actionable diagnostics, not silent switching that changes which code is tested. Require Python >=3.12. Missing tools must fail clearly with guidance to install suitable system development packages or run ./dev setup. Check only what the requested command needs; no mandatory full dev extra for a stdlib-only run, automatic installation, global pip, or automatic venv creation.
- Make test, test-parallel, lint, check, coverage, run and package work with the selected interpreter; retain existing arguments, output, exit-status and cleanup/purge semantics. Source-based commands must run/import the invoking checkout's current sources, including relevant subprocesses, not a stale globally installed Devlegate or an editable installation of another checkout. Use existing module entry point and narrowly scoped import path/working-directory handling as sufficient; do not globally inject source paths into isolated artifact-installation verification or contaminate selected ticket source packaging. Preserve actual packaged-artifact tests as artifact tests. No runtime dependencies or permanent wrapper framework.
- Preserve existing CI/release setup path and package/native-install behavior, selected-source packaging and distribution validation. CI can continue to explicitly use ./dev setup and .venv; do not redesign release workflows. No privilege-requiring installation during regression tests. Inspect affected current tests and documentation; adapt only necessary development-helper assumptions. Update help and development documentation for both supported workflows, including how to choose an interpreter, synchronize submodules and diagnose missing tools; keep project-owned worker instructions coherent.
- Keep the implementation small: prefer a common interpreter-selection helper and reuse the existing setup/synchronization and package tooling. Do not turn this into environment provisioning, dependency lockfiles, platform-specific package installation scripts, generic command runners or runtime support for other projects. If a substantial unrelated change is required, report its concrete boundary and smallest alternative rather than expanding scope.

## Acceptance criteria

With Python >=3.12 and suitable development tools available outside a repo-local .venv, the normal ./dev commands work without creating .venv, installing Devlegate, or using stale installed code. Existing explicit ./dev setup creates the local environment and the same commands work there; CI keeps its existing behavior. Standalone submodule synchronization has no Python package/environment side effects. Missing dependencies fail actionably without implicit installation. Package builds and native-install delegation retain existing artifact/source identity guarantees. No runtime or installed-product interface changes.

## Required regressions

1. Representative real source checkout without .venv, with a suitable available interpreter and tools: demonstrate ./dev run uses current source (including a conflicting installed source where feasible), a focused ./dev test and ./dev lint succeed; no local environment or installation created. Exercise interpreter selection/missing-tool diagnostics without network access or requiring system package changes in tests.
2. Existing local environment path: preserve explicit setup, selected interpreter and ordinary command behavior; reuse relevant tests/test_dev_setup.py fixtures and existing CI instead of duplicating a complete test matrix. Demonstrate the independent synchronization command in representative clean and refused cases without environment creation; existing pinned-submodule safety tests remain valid.
3. Check test-parallel/coverage/check/package routing, argument and failure propagation with the selected interpreter, using minimal focused proof. Verify packaging with representative existing source/artifact tests, including no accidental import of invoking source in isolated artifact checks and unchanged selected ticket source behavior. Do not run native-install on the reviewer's or worker's host to prove routing.
4. Report exact commands and focused results for both modes available, production/tool/test LoC delta and any unavoidable limitations. Run ./dev lint and git diff --check; exact-checkpoint hosted CI remains required. No repeated unrestricted local test suites.

## Operational end state

Source-tree tools and documentation only. No migration, automatic self-host update, new runtime state or deployment action. Existing installed Devlegate remains unaffected. The ordinary reviewed integration and explicit operator-owned installation workflow remain unchanged.
