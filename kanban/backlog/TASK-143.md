---
"type": "devlegate.ticket"
"title": "Execute and recover durable historical checkpoint repair"
"depends_on": ["TASK-142"]
---

## Current scope — 2026-12-27 (A00–A11 reconciliation)

Planning reference: `docs/architecture/deep-audit-program-2026-12-27.md`. Frozen audit product c2e5de4d716dcaddaf1b680d1f3e399c21219a98; observed TASK-266 integrated baseline 8c97d9def8730d48dd898f9ed5ffee5bdf752508 (schema 21). Rebaseline at admission. This historical repair chain remains deferred; obsolete pre-G5 mechanism assumptions are not implementation authorization. Any approved exceptional repair must retain exact attempt and independent native result/retirement evidence; no revival of legacy journals or destructive fallback. Curator must first decide whether the exceptional repair contract is still needed; prefer existing explicit operations/HOLD. Do not move to TODO or implement this chain as a side effect of TASK-139.

## Superseded implementation direction — 2026-11-28

**Frozen in backlog; do not schedule or implement this specification.** The three-phase audit and integrated TASK-198–202 supersede the historical repair/adoption chain. Ordinary continuation of a currently proved failed generation remains TASK-139. No historical lost-ownership adoption, native update-base recreation, synthetic receipts or new repair stages. The original text below is retained as historical context pending any explicit reviewed abandonment disposition; it is not current authorization. Do not move this ticket manually to a terminal board or mark it done.

## Milestone

TASK-139 historical repair decomposition: 4/5 — Git effect and replay, no successor yet.

## Goal

Consume the exact authorized `historical_repair` intent from TASK-141 through the shared source-bound rewrite transaction of TASK-142, preserving displaced history and producing a durable, verified `repaired` checkpoint based on current product HEAD.

## Context

The retained failed worker checkpoint must survive an authorized product-base rebase even when the original active execution is gone. An old failed generation remains failed; the operator's historical assumption is bounded to its exact observed identity. Do not pretend it is an active execution.

## Required behavior

1. Under owner serialization, reobserve the admitted exact reports, review binding, ticket/control/product identities, no worker, clean registered worktree/common-dir/branch/HEAD, submodule topology and expected local/remote ref heads. Refuse if any is missing or drifted.
2. Persist durable stage and **pin original failed checkpoint/displaced evidence before changing any ref or worktree**. Keep original review/report files immutable. Guard local refs by expected-old CAS and published remote branch by exact `--force-with-lease` when separately authorized.
3. Call TASK-142's common source-bound linear `git rebase --onto` transaction; do not clone/refork its Git rewrite. Prove full expected commit count/content lineage, correct target parent chain and clean workspace, then store repaired head/new effective base and rewritten evidence identity.
4. Persist and recover `admitted/pinned/local-pending/remote-pending/repaired` stages across process crash/owner restart. Re-observe effects idempotently; changed remote/local ref, rebase conflict or uncertain effects fail closed with displaced originals pinned, no duplicate rebase and no false `repaired`.
5. Do **not** admit or start any fresh worker in this ticket. A `repaired` historical intent is handed to TASK-144 later. Active-only update-base behavior remains intact.

## Acceptance criteria

- With a disposable real-Git reviewed -> failed -> deferred/requeued candidate, two or more failed-attempt commits, and advanced product, explicit operator repair produces a new clean linear code head rooted in the current product, while old exact checkpoint/ref and review/report remain provably intact.
- Restart in each durable stage recovers or blocks deterministically; publication uses recorded expected remote predecessor; success is distinguishable from merely admitted.
- No stale authorization, unrelated workspace, worker or ref can be mutated.

## Required regressions

Success and restart in stages; injected crash before/after evidence pin, before/after local rebase/ref CAS and remote lease; changed local/remote head, missing/dirty/locked/foreign workspace, submodule mismatch, product/control drift, rebase conflict, forged count/identity, concurrent commands. Verify old refs/reports unmodified. Ruff and exact-checkpoint CI.

## Boundaries

No TASK-134-specific code or real resource mutation, no fabricated active `execution_*`/BOUND state, alternate rewrite path, reset or migration. No successor execution until TASK-144.
