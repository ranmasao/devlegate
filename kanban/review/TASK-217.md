---
"type": "devlegate.ticket"
"title": "Remove unreachable pre-launch product descendant adoption"
---

## Milestone

Devlegate 0.5.8 post-audit architecture program, TASK-213 L6a (A5.G2.1/G2.6/A6.D5). Bounded deletion of a dead product mutation path, not a change to product drift or integration policy.

## Goal

Remove the unreachable pre-launch product descendant adoption and its solely owned durable transition, while retaining the admitted execution base, current resource binding, worker context provenance and all supported drift/reconciliation behavior.

## Context

At integrated L4 base 8310136212a9ca3463bda7d3dea81b0d6ff8aedd and L5 candidate 81b8e4d51026761374d59380c13bfa39feb5ca5c, runtime._prepare_execution_workspace requires a non-null execution_resource_binding before calling _adopt_unstarted_product_descendant. The callee returns admitted_base immediately when that binding exists. Its remaining product observation, fast-forward admission, effect and replay logic is therefore unreachable through that caller. Confirm all current callers and state readers/writers against the actual admitted base, including tests and historical evidence. execution_admitted_base_head is consumed by load_worker_project_context; do not remove or change that provenance merely because other transition fields are redundant.

## Required behavior

- Remove _adopt_unstarted_product_descendant, its no-op call and solely obsolete helpers, imports, fields, writers and clear-state entries after confirming current consumers. In particular inventory execution_product_transition, execution_product_predecessor and execution_validated_product_head; delete only those without a separate supported contract. Preserve execution_admitted_base_head and its distinct worker project-context semantics wherever live. Do not retain an executable compatibility alias or private/test-only route to the removed effect.
- Preserve the exact admitted base of a bound pending execution, existing refusal of unbound pre-worker state and current running-worker product observation, reconciliation, zero-delta retry, control-descendant adoption and accepted product integration. _merge_accepted_product_descendant is not this obsolete mechanism. No changes to product drift policy, checkout synchronization, worker admission, resource identity, checkpoint/publication, or integration authority.
- Account for retained obsolete state: refuse an unsettled legacy product-transition intent before admission or effects, with a specific upgrade diagnostic; never replay, silently discard or manufacture proof for uncertain effects. Distinguish proven settled historical evidence and redundant non-authority fields from actionable intent. Preserve immutable historical evidence; use only the smallest justified refusal, not a replacement validator/recovery protocol. No production migration or automatic clearing of uncertain state.
- Preserve existing independent regressions, including test_unbound_preworker_state_cannot_adopt_product_descendant and supported product-drift/worker-context behavior; narrow obsolete-specific assertions only where their underlying contract no longer exists. Add only representative missing proof for a distinct retained boundary. No unrelated deletion sweep, fixture rewrite, new durable state or CI-policy change.

## Acceptance criteria

No live or test-only path can authorize the removed pre-launch adoption effect. A complete current reference/consumer inventory explains remaining fields/literals and historical references. The bound execution remains pinned to its admitted base under pre-launch product advance; the supported observation and reconciliation policies remain unchanged. Unsupported unsettled legacy transition refuses without new state or Git effects; ordinary valid idle/pending startup remains functional. Demonstrate net deletion and explain any retained still-live field rather than forcing a LOC target. No replacement transition or migration.

## Required regressions

1. Existing unbound pre-worker product-descendant refusal: real remote descendant, unchanged local product, no created workspace/transition or fabricated binding. Retain the supported startup rejection and exact admitted provenance.
2. Bound pending execution with a product descendant: exercise the supported preparation/continuation path, demonstrate no pre-launch adoption or mutation of admitted base, and preserve the current observable drift outcome. Reuse existing real-Git coverage where sufficient; avoid recreating the deleted private route as a fixture.
3. Retained unsettled obsolete transition: constructor/owner startup refusal before new runtime payload/revision or Git effects; preserve retained state and resources. A modern valid idle/pending state still loads and progresses. If actual prior shapes differ, use representative authentic forms and document the distinction without reproducing the old stage matrix.
4. Supported running-worker product drift/reconciliation, worker context provenance, current control descendant and accepted integration regressions remain functional; run representative existing tests, not a new general matrix.

## Operational end state and upgrade

The integrated checkpoint must be independently self-hostable. Quiesce the admitting runtime and settle outstanding operations; preserve SQLite/WAL, WIP, immutable reports/reviews, pins and independent current proofs. No automatic migration or clearing of uncertain effects. If an actual stopped local installation contains incompatible legacy state, report its exact boundary; only separately authorized one-shot untracked repair of proved settled state, with backup/dry-run and validation. Install matching CLI/daemon artifacts and verify fresh ready ping/status before scheduling. Report exact remaining references, production/test LOC delta and focused test results, ./dev lint and git diff --check; exact-checkpoint hosted CI must be green.
