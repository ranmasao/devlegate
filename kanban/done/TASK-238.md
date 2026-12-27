---
"type": "devlegate.ticket"
"title": "Prevent passive runtime authority probes from falsely blocking owner acquisition"
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. Explicitly scheduled as a bounded independent correctness task. A09/A10 reinforces distinction between observation and mutation permission, not a reproduced false lock incident. Revalidate exact interleaving after current schema changes before editing. If the claimed race is gone, report evidence rather than invent a new locking design. No change to genuine absence guard.

## Milestone
Residual O2 / TASK-213 correctness boundary. Backlog until explicitly scheduled; independent of TASK-235. Not a new locking architecture or prerequisite for current inventory simplification.

## Context and goal
At product b9445a8831cf767b494bdf41e957fde54992ce36, runtime_locator.py:148–161 daemon_authority_present takes a transient LOCK_SH|LOCK_NB on the same lock file used by runtime.py:3467–3480 _lock (LOCK_EX|LOCK_NB, immediate "another instance" refusal). A passive observer can therefore overlap an exclusive acquisition and cause false startup refusal without an actual owner. This is a source-level possible interleaving, not a reproduced self-hosting incident. The distinct absence_guard holds shared exclusion over an actual stopped read; that is necessary protection, not mere presence observation. _mutation_owner_live reads /proc/locks and returns False on unsupported/unavailable observation; it is not sufficient proof of absence and must not be blindly substituted for safety checks. CLI stop/restart readiness, decommissioning, systemd and native-install use authority observations in conjunction with genuine effect/retirement proofs.

## Required behavior
Rebaseline actual callers before implementation. Distinguish display-only presence, readiness/effect observation and guarded absence/exclusive admission. Remove unnecessary passive lock probes, and provide a narrow proven remedy for transient passive-observer interference with startup/acquisition while retaining real exclusive ownership, guarded stopped observation, restart handoff and genuine absence proofs. Choose the simplest sufficient existing mechanism; no second authority/store, lock-file unlink/recreation, speculative /proc-only absence inference, platform-specific fallback that weakens proof, indefinite waiting or blanket retry. Unknown observation remains unknown/refusal when needed for safety. Preserve native-install/stop/restart/decommission and matching receipt semantics, no new migration or general lock protocol. If a safe bounded change cannot be established, report the exact blocker rather than silently relaxing exclusion.

## Required regressions and acceptance
Demonstrate the actual passive-probe vs startup interleaving with causal synchronization on disposable real OS lock(s), and the corrected outcome without relying on fixed sleeps. Real competing owner still excluded; a held absence guard still excludes mutation for its lifetime; readiness/retirement uncertainty does not authorize effects. Reuse existing locator/CLI/daemon lifecycle tests; focus on the specific boundary, no large new fixture matrix. Report proven outcomes and any unsupported observation. Focused tests, lint, diff check and exact-checkpoint hosted CI. No local full-suite rerun solely for this task.
