---
"type": "devlegate.ticket"
"title": "Keep native-install build artifacts at stable revision-specific paths"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. Explicitly scheduled as an independent small packaging task. Keep build output identity separate from invocation diagnostics and installed-manager state (TASK-273/267); do not combine with mixed-schema preflight or change runtime DB. Existing goal/criteria remain.

## Milestone

Independent native packaging tooling fix; backlog, not a prerequisite for the current architecture replacement.

## Goal

Prevent repeated native-install invocations for the same source revision and target from accumulating duplicate persistent build artifacts in new directories. Retain explicit rebuild and reinstall behavior, including repair of a damaged installed runtime or previous build artifact.

## Context

tools/native_install.py currently creates a unique native-install-* directory beneath the selected output directory, places restart-inventory.jsonl and stop diagnostics there, and passes that directory to the native builder as its output directory. Consequently identical source revisions accumulate separate native packages. Existing Candidate validation and native package provenance, output directory handling, and Arch/Debian packaging conventions should be reused.

## Required behavior

- Give the retained native build artifact a deterministic destination within the selected output root, distinguished by exact source revision and native target (including architecture where applicable), not just the development version string. Reuse existing naming/output conventions where sufficient. Repeated builds of the same source/target replace the previous artifact rather than accumulating copies.
- Keep native-install an explicit rebuild and reinstall operation. Do not skip building, installing, or service restoration merely because the checkout, package version, or installed payload matches. An operator may deliberately repair a damaged runtime or overwrite a defective build artifact. No build cache or automatic up-to-date shortcut.
- Build in temporary staging as needed; validate the complete artifact before replacing the previous retained artifact, using safe same-filesystem publication where applicable. A failed build must not destroy a previously usable artifact. Install the exact validated result; preserve existing package ownership, provenance, artifact identity checks, graceful stop and restart, failure handling and readiness guarantees.
- Separate per-invocation restart inventory and diagnostics from the retained build output. Preserve required recovery diagnostics without retaining another full package copy solely because an invocation has a unique journal. Clean up temporary build outputs on ordinary completion/failure where safe; do not delete unrelated or historical artifacts automatically. Preserve necessary recovery evidence for uncertain installation effects.
- Respect explicit output-directory selection and supported Debian/Arch targets. No new runtime dependencies, migration, cache database, global fingerprinting subsystem, automatic self-update or unrelated service-management redesign.

## Acceptance criteria

- Two successful native-install invocations from the same checkout and target both rebuild and reinstall, but retain one package at the same deterministic destination. Different source revisions sharing a development version do not overwrite each other's retained artifacts.
- Validated rebuild can replace a damaged previous artifact; failed build preserves the previous valid artifact and existing failure/restoration behavior. Existing native package verification remains effective.
- Document the output and diagnostic locations and cleanup behavior. Run bounded affected native-install/packaging tests, lint and complete cumulative BASE-to-WORKTREE check. Independent hosted CI is Reviewer-owned; no unrestricted local suite.

## Required regressions

- Repeated same-revision native-install with active and stopped service inventory: both invocations execute normal build/install semantics; no duplicate retained package; required restart diagnostics remain attributable.
- Different revisions with identical package version and distinct target/output selections: deterministic, noncolliding retained destinations.
- Existing valid artifact followed by failed or invalid build: old bytes preserved; no installation of an unvalidated artifact; stopped services handled by existing restoration policy.
- Previously damaged build artifact replaced by a validated rebuild; installed runtime repair remains possible without an up-to-date shortcut. Preserve existing supported package ownership/provenance and exact installation verification; exercise both native adapters with appropriate bounded fixtures.
