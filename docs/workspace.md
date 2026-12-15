# Workspace inventory and prune

```sh
devlegate workspace ls --json
devlegate workspace prune --dry-run --json
devlegate workspace prune --apply --limit 20 --request-id prune-2026-11-13 --json
```

`workspace ls` and the default `workspace prune --dry-run` are local advisory
inventory. Both use table output by default and support `--yaml` and `--json`.
They enumerate the union of direct configured execution workspace children,
relevant local worktree registrations (including execution branches registered
elsewhere), and local execution refs. Orphan directories, registrations with
missing paths, and ref-only resources remain visible without a valid ticket.
Symlinks and foreign paths are not entered. A recognizable name identifies a
ticket coordinate, never proof of topology, custody or authority.

Each query attributes committed ticket state to one captured canonical control
revision. Missing, ambiguous and malformed evidence is explicit; working ticket
edits do not redefine that state. `outside-policy` identifies a resolved non-done
ticket. All other rows are `unproven`: advisory candidates pending actual apply
checks, never eligible/disposable proof. Registration HEADs, local ref heads,
path presence and registration locks are separate non-atomic samples; resources
can move or disappear during or after the read. Administrative conflicts and
cleanliness are not comprehensively checked. Use `inspect workspace ID` for
detailed safe local topology and cleanliness observations. Published active
progress is separately attributed and may be stale.
The human table summarizes ticket state, local resource observations, policy and
conflicts. JSON/YAML retain exact observed paths, branches, refs and sampled HEADs;
`workspace_root` plus a recognized ticket ID gives its configured path. Scope-wide
uncertainty is stated once rather than repeated as per-resource diagnostics.

These commands require the running service but use independent authenticated read
admission, sharing two slots and the 1.75-second deadline with inspection.
They remain available during worker/owner activity; capacity, deadline,
disconnect and shutdown can refuse/cancel a query. They do not fetch, contact
remotes, refresh indexes, save cursors/receipts, launch work or grant cleanup
leases or confirmation digests. Upstream is **unknown/not checked**, never absent.
Remote-only resources are outside this local scope. Published owner cleanup/status
can separately describe its own remote observations.

Inventory is capped at 10000 resources. Preview defaults to 100, with `--limit`
from 1 to 10000. `scan_complete` refers only to the declared local scope, not
remote completeness or an atomic snapshot. Truncation and discovery errors are
explicit; excessive discovery or output can refuse the query.
Oversized read responses return an attributed `response_too_large` refusal; use
`workspace prune --dry-run --limit` with a smaller limit or inspect a specific ID.
Dry-run is not an exhaustive prediction of apply's cohort or effects: apply and automatic cleanup
still discover remote-only resources and independently run all disposal proofs.

Prune **apply** uses the retained `cleanup-workspaces` mutable owner admission and
cleanup engine. `retired` reports completed removal. Failed applies report
independently observed worktree, local-ref and candidate outcomes; remote errors
are blockers, never absence.
An apply records a bounded immutable cohort and durable request receipt before
effects. Reusing its request ID with the same options returns the recorded result;
an interrupted admission resumes only that cohort after restart. Use a new request
ID for a fresh attempt after resolving a blocked outcome. Admission and durable
writes retain the runtime revision and authority checks. Worktree registration,
locks, dirty files, submodule integrity, independent resource generation evidence,
execution dependencies, exact local-ref compare-and-delete, and candidate leases
remain mandatory. Failed stages are reobserved on retry.
Remote workspace branches are not publication resources or deletion subjects.
Candidate release requires its exact native retirement authorization and completed
consumers; an independent inspection/transfer pin can remain after candidate release.

Only a durably done, integrated execution with its accepted report, published
product checkpoint, and independently bound resource generation qualifies.
Live, backlog, review, accepted-but-unintegrated, abandoned/archived, and historical
unbound resources are retained. Automatic done-ticket cleanup, including immediate
integration retirement, requires this same generation provenance. There is no
`--force` provenance bypass. Reports, reviews, binding
evidence, and other audit history are retained.

Prune never resets execution continuity or makes a backlog ticket runnable.
`inspect workspace <ticket-id>` provides an independent compact local observation
of the requested ticket and workspace, not disposal eligibility or authorization.
See [workspace observation](clean-preview.md) for its schema and limitations.
Use `devlegate reset T-1` to request a fresh attempt of the same ticket.
Reset is an owner-managed lifecycle operation; workspace pruning remains an
independent resource maintenance operation. The public `clean` domain is removed.
See [reset and recovery](reset.md).
