---
"type": "devlegate.ticket"
"title": "Give each worktree generation a private temporary filesystem view"
"depends_on": ["TASK-312"]
---

## Milestone
Capability isolation, agent scratch lifetime; no general sandbox policy.

## Goal
Make the worker and its descendants see a private /tmp (and /var/tmp where needed) backed by disk scratch owned by the exact worktree generation. Remove unmanaged worker-side host /tmp pollution, while preserving same-session continuation.

## Context
TMPDIR alone cannot redirect absolute paths such as /tmp/opencode. Linux mount namespaces can bind a dedicated generation scratch directory over /tmp; no full container needed. Existing cgroup containment proves descendant retirement but not filesystem confinement. Scratch must not enter Git checkpoints, and provider session storage must not be accidentally discarded.

## Required behavior
- Use a minimal Linux-native mount namespace/bind mount mechanism with a capability probe, private propagation and unprivileged user namespace support where required; evaluate existing launcher/supervisor and supported packaged forms. Prefer stdlib/available system tooling, no generic container framework or mandatory new dependency without demonstrated need. Explicit unsupported diagnostics and fail closed for an enabled private-temp guarantee; no silent host /tmp fallback labelled isolated. Do not equate this slice with full security sandboxing.
- Allocate disk-backed scratch adjacent to, but outside, the tracked worktree under the existing exact generation resource owner. Stable contents per generation: preserve across temporary provider holds, resume, service restart and same-generation rework; remove with generation retirement/RESET replacement/abandonment under existing custody and exact descendant-retirement proof. A failed/held retirement retains both. Never reuse another generation's scratch; never checkpoint it. No separate persistent per-file registry, schema migration, periodic global scan or unconditional recursive deletion. Owner and new namespace remain separate; no mount leaks/foreign path follow.
- Explicitly expose required scoped worker tool endpoint/config and provider/session dependencies, not operator IPC by virtue of temp mount. Preserve stdout/JSONL, exact session, OpenCode tool availability, process/cgroup identity and retirement, deployment layout; no blanket change to unrelated filesystem permissions yet.
- Apply same owned-root discipline to affected test fixtures, including intentional killed subprocesses. Remove old direct global /tmp allocation paths and obsolete tests; preserve current proof semantics. Document known exceptions to private temp, including any external host-side processes, without claiming zero host leaks outside this boundary.

## Acceptance criteria
Real inert worker and descendants writing literal /tmp/opencode and TMPDIR see only own scratch; host and other generation files unaffected. Exact continuation sees original files; replacement generation starts clean; successful retirement removes scratch with worktree. Recovery holds or refuses correctly for unsupported or ambiguous state, no host-wide effects. No duplicate lifecycle mechanism or dead predecessor test/code.

## Required regressions
Representative real Linux namespace capability/unsupported probe; disposable two-generation worker and child isolation; interruption/resume with exact session and preserved scratch; retirement/RESET at existing independent boundary, host sentinel unchanged and no scratch in Git checkpoint. Reuse existing cgroup and worktree proof families, no duplicated crash matrix; verify packaged launcher path. Focused tests, lint, complete cumulative check; hosted CI with explicit real capability proof.
