---
"type": "devlegate.ticket"
"title": "Isolate managed Git metadata and control authority from implementation workers"
"depends_on": ["TASK-313"]
---

## Milestone
Bounded worker/control filesystem boundary, third slice of capability-isolation program.

## Goal
Permit code editing and representative build/test commands while denying implementation worker and descendants direct access to managed Git administrative paths/history/refs, control worktree, runtime store and administrative IPC. Preserve owner Git/checkpoint/integration/recovery authority.

## Context
The managed worktree .git file points to shared repository metadata. Prompt/adapter rules and process containment are not kernel filesystem enforcement. Private temporary view and scoped tool IPC already provide a launch boundary; use those rather than parallel launch frameworks.

## Required behavior
- Define the precise managed resources and access matrix for implementation workers. Use appropriate Linux-native mount namespace projection/bind and/or Landlock policy with feature probes; hide or deny .git and all managed administrative/control/state paths, including alternate path/symlink access; permit assigned source editing/builds and scoped read-only Change Explorer and other authorized tools. Prevent direct administrative IPC use, including same-UID path access; retain owner authority, not a new Git implementation. Cover inherited descriptors and subprocesses relevant to this boundary. Do not equate hiding .git or removing git from PATH with enforced denial.
- Preserve existing worktree content/identity, exact session/WIP and checkpointing, native containment, Git effects and recovery. No copy-tree synchronization or speculative generic sandbox/container layer without separately approved architecture. Host credential, network, arbitrary host filesystem policy and other role matrices remain deferred except where required to enforce this exact boundary. Explicitly document residual access and unsupported hosts; fail closed for required enforcement, no silent fallback claim.
- Assess supported wheel/source/standalone/deb/Arch launch and common dependency/build tools. No broad allowlist of host private data, no mandatory Landlock ABI version without proving need. Retire superseded policy/mechanisms, duplicated code and tests only of obsolete implementations. No migration or new schema unless separately authorized.

## Acceptance criteria
A real contained inert implementation worker cannot read .git/managed Git administrative data or use Git to inspect/update managed repo refs, mutate control or access internal runtime DB/admin IPC, including via child processes and alternate paths; can edit assigned source and run representative tests, authorized tool operations still work, owner checkpoints unchanged. Explicit unsupported capability and residual limitations, no unproved full-sandbox claim.

## Required regressions
Use disposable real Git and live worker witnesses for denied .git/direct metadata, alias/symlink/child and control/state/admin routes, retained edit/build/tool/checkpoint, retirement plus resume; verify supported packaging and capability diagnostics. Extend existing witnesses at the narrowest sufficient boundary, no duplicate matrix. Focused checks, lint, cumulative check and independent hosted proof.
