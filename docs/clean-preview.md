# Local workspace observation

`devlegate inspect workspace <ticket-id>` queries the running service through
authenticated IPC. Human, `--json` and `--yaml` views describe the same compact
local observation. A missing service is an error. Inspection never starts a
runtime or worker and never authorizes reset, prune, retirement or reuse.

## Current contract

The result uses `devlegate.inspect-workspace.v3` with `object_type: workspace`,
the exact `object_id`, `informational: true`, `mutation_authorized: false`,
`observation` and actionable `blockers`. There is no confirmation identity,
digest, authority projection, evidence export or completeness token.

`observation.ticket` attributes the exact canonical requested ticket's state and
path to `control_head`, captured from the configured registered control checkout.
Only the selected canonical paths and blob are read. Ambiguous, missing or
nonregular requested identity refuses; unrelated workflow validity and report,
review or ticket history are not prerequisites.

`observation.resources` describes the configured workspace path, path presence,
recognized/foreign/unsafe/unknown topology, registration and its separately
labelled availability, expected local ref and its observed HEAD or absence,
current branch/HEAD, lock and administrative conflicts, and dirty state.
Unavailable observations are distinct from absence. `dirty: unknown` never means
clean. An absent path can still have a retained registration or local branch.
Foreign and symlink topology is refused before status inside that resource.
Current recognized topology does not prove historical physical continuity.

`observation.known_progress` selects only the requested ticket's execution,
phase/stage and worker-running flag from existing immutable owner progress.
Its source is explicitly last-published and potentially stale. No matching
publication leaves these fields null; it does not prove worker absence. A
published active worker prevents a cleanliness sample. Service inspection remains
the source for broader owner diagnostics.

## Read-only boundary and bounds

The query shares ticket/execution inspection's two independent read slots,
1.75-second overall budget, output limits, disconnect cancellation and shutdown
protection. It occupies no repository-owner observation slot, including during
worker supervision. Slow, overloaded, expired or cancelled reads refuse or return
an explicitly partial observation; status and lifecycle admission remain separate.
Workspace ls and prune preview retain their existing owner machinery and policy.

No live upstream round trip, fetch, full workflow reconstruction, report/review
retrieval, generation-directory scan, evidence hashing or owner-state traversal
is performed. Local registration/ref coordinates are bracketed, and concurrent
removal or movement yields partial/refusal rather than false clean or absent.
This is a point-in-time sample, not a filesystem lease against external writers.

Git reads disable optional locks, lazy fetching, replacement objects, hooks,
fsmonitor and untracked-cache writes. Status uses the same effective-filter gate
as resource proofs. Configured unused clean/process drivers are safe; effective
drivers selected by tracked-path attributes refuse before status. Worktree/index,
info, inherited global/system attributes, includes and attribute macros are
resolved by Git without invoking conversion programs. Configuration drift and
malformed/unavailable preflight observations leave cleanliness unknown.
Initialized nested submodules pass their own topology and filter gates; parent
status ignores them until those checks. No index refresh, ref update, SQLite
write or durable evidence change belongs to this query. The existing trusted
local administrator boundary still applies to concurrent configuration changes.

## Reset and upgrade

[Reset](reset.md) derives its own exact bindings and retirement journal without
prior inspection. Prune apply likewise re-observes its own disposal proof.
Private canonical admission digests, generation receipts, reports, reviews,
pins and effect proofs remain independent and intact.

Install matching CLI/service artifacts at the quiescent upgrade boundary in
[Development](DEVELOPMENT.md#lifecycle-outcomes-and-quiescent-upgrade). Preserve
SQLite/WAL, actual WIP, immutable reports/reviews/journals, pins and resource
proofs. Require a new ready ping, published status and an attributed local
workspace read before scheduling. No migration, mixed-version protocol or
runtime repair is introduced.
