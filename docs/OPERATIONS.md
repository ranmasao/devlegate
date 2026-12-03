# Devlegate Operations

This is the operator reference for using the Devlegate service.
The [README](../README.md) is the project overview; [Architecture](ARCHITECTURE.md)
covers ownership and implementation boundaries.

## Historical Workspace Cleanup Inventory

Use `devlegate workspace ls --json` for an independent local advisory inventory,
`devlegate workspace prune --dry-run --json` for a bounded preview, and
`devlegate workspace prune --apply --limit 20 --request-id <id> --json` to apply.
See [workspace inventory and prune](workspace.md) for local scope and apply receipts.

The owner attempts historical cleanup on its first idle iteration after startup
or restart, then no more often than every 300 monotonic seconds. A pass runs on
the next idle scheduler iteration after it is due; scheduler activity can delay
it. Accepted-integration cleanup runs separately and immediately. Control changes
are reconsidered on the next historical pass, and restart starts a new pass.

The owner refreshes the read-only inventory after each historical pass, including
an interrupted pass when observation is possible. `observed_at_unix` is the wall
clock time of that inventory attempt; its age can be computed against the current
wall clock and is subject to clock adjustments. It does not guarantee current
repository state. `scan_complete` is false on observation failure or when the
10,000 candidate limit is reached. Non-done tickets remain visible as blocked,
but do not count as actionable blockers and do not receive per-candidate
retirement proofs. Mutation always uses fresh proof.

## Adopt A Project

Start with an existing Git repository, its intended product branch, a configured
remote, and working Git authentication. From the repository root:

```sh
devlegate init my-project
```

Inspect and complete the generated `.env`, `.devlegate/project.md`, templates,
and role artifacts using the project's own change-management process. Then
return to a clean valid checkout and initialize the separate workflow history:

```sh
devlegate control init
devlegate check
```

`init` prepares project-owned setup; it does not start execution. The project
owns its documentation and decides how generated changes are accepted.

First control bootstrap uses `git worktree add --orphan` when available. With
older Git (including stock Debian 12 Git 2.39), only a failed native attempt
followed by usage-option proof of missing support can select the isolated
fallback: `worktree add --detach --no-checkout`, `symbolic-ref HEAD` to the exact
control ref, then `read-tree --empty`. Both paths create the same root workflow
skeleton and publish with an absent-ref lease. The declared Git >=2.31 dependency
is unchanged; this is not acceptance evidence for every distribution.

The fallback never checks out product files. After interruption, a registered
unborn control worktree with an empty or exact partial skeleton index can resume;
an exact committed skeleton can retry publication. After publication, normal
remote attach applies. A detached intermediate, foreign files/index, uncertain
registration or failed observation stops initialization and preserves evidence.
Inspect the reported path, Git worktree registration, HEAD and index before
manual recovery; do not blindly remove or prune them. Capability probing is
limited to failed first bootstrap, never existing attach or execution polls.

## Runtime Upgrades

A package install does not replace code already loaded by a running service.
Upgrade the wheel or standalone executable, stop or checkpoint the service, run
`devlegate upgrade-templates`, review the project-side diff, and restart the
service. The next worker launch then uses the upgraded packaged worker prompt and
the corrected materialized Architect and Reviewer contracts. Use
`devlegate upgrade-templates --check` and `devlegate render --check` for read-only
drift diagnostics. Customized project templates fail with manual merge guidance
instead of being overwritten.

If `upgrade-templates --check` reports customized templates or a manifest,
preserve the project-owned changes, merge the packaged update manually, then run
`devlegate render --check`; do not overwrite the conflict. A restart reloads the
Python-packaged worker prompt only for newly admitted executions. Existing
executions retain their bound prompt. Compare
`STATE_DIR/prompts/<execution-id>.json` files: `prompt_sha256` identifies the
persisted exact prompt, and the newly admitted execution records the new digest.
The operator must install, restart, and verify each service host separately.

Review-protocol migrations are external one-shot operations, not runtime or CLI
features. Existing `reviews/.devlegate-review-v1` files are inert historical data:
their presence, content, modification, or ancestry does not alter runtime behavior.

## Select A Project

The preferred selector is a registered alias:

```sh
devlegate @my-project status
```

An explicit environment file is equivalent and works from any directory:

```sh
devlegate --env /path/to/repository/.env status
```

Without either selector, commands use `./.env` from the current directory.
`@ALIAS` and `--env` belong before the command and are mutually exclusive.
Aliases are local names; repository identity, `state_key`, runtime
paths, and systemd unit names do not depend on the alias.

Register or inspect projects with:

```sh
devlegate project alias my-project /path/to/repository
devlegate project list
devlegate project resolve @my-project
devlegate project identify /path/to/repository
devlegate project rename my-project new-name
```

Each repository root has at most one registered project and uses its
root `.env`. Directory adoption resolves to that root. Fleet-wide orchestration
is not implemented.

## Service Hosting

The explicit start command is the normal entry point:

```sh
devlegate start
```

Bare `devlegate` displays help. Package installation does not provision host
policy or project service units. Use `devlegate host install` to install
per-user host policy separately when needed.

It chooses systemd user supervision when the current user manager is usable and
the exact project unit can be safely managed. Otherwise it runs attached to the
current terminal. This fallback is not an internal detached service.

Explicit attached forms are:

```sh
devlegate foreground
devlegate once
```

`foreground` remains attached and continuous; `once` performs one scheduler
pass. All modes use the same service authority and local Unix IPC boundary.
The systemd backend uses `systemctl --user`, project-specific units, and the
active user's XDG configuration tree. It never silently adopts an unmanaged or
cross-project unit.

Inspect or control a service with these commands:

```sh
devlegate status
devlegate stop
devlegate restart
devlegate @my-project service status --supervisor systemd
```

The `service` command is an advanced explicit control for a systemd user unit;
normal `devlegate start` chooses systemd automatically when it is usable.

```sh
devlegate @my-project service install --supervisor systemd
devlegate @my-project service start --supervisor systemd
devlegate @my-project service stop --supervisor systemd
devlegate @my-project service remove --supervisor systemd
```

`status` separates service state from execution phase and operator state. A
healthy running service proves ownership through its IPC endpoint; persisted
`agent_running` state alone is not proof. If authority exists but safe IPC is
unavailable, clients fail closed.

## Logs And State

SQLite runtime state is operational bookkeeping, not product or
workflow history. By default state is under `$XDG_STATE_HOME/devlegate`, or
`~/.local/state/devlegate`; `STATE_DIR` may override it.

For internal hosting, service output is stored at:

```text
STATE_DIR/logs/<state-key>/service.log
STATE_DIR/logs/<state-key>/executions/<execution-id>.log
```

Direct and external hosting inherit the service stream from the caller or
supervisor, while Devlegate still owns execution-log persistence. Logs are
diagnostic navigation, not substitutes for reports, checkpoints, runtime state,
or Git history.

Ticket log selection applies one global tail budget across ordered executions;
follow continues from the selected cursor and discovers later executions until
integration. Execution follow ends at its durable report instead. Follow's
historical-evidence cache assumes a local filesystem with reliable inotify and
immutable Git-managed evidence between notifications. Watch loss, overflow, or
changed validated evidence fails closed. Writes through mmap or remote clients
that bypass inotify are outside this assumption. Finite snapshots do not install
a follow watch.

For each admitted worker, Devlegate writes an access-controlled diagnostic at
`STATE_DIR/prompts/<execution-id>.json`. It contains the exact UTF-8 prompt text,
its SHA-256, directive, ticket and execution identity, and bound review identities.
The service log records only prompt construction and successful stdin delivery by
execution ID and digest; it does not log prompt content. A transport failure is
reported separately and never logged as successful delivery. Treat prompt
diagnostics as confidential runtime state because ticket and review text can be
private.

Machine-readable output is available where supported:

```sh
devlegate status --json
devlegate status --yaml
```

Status includes the scheduler's complete plan in both formats. `--json` and
`--yaml` are mutually exclusive. Service and worker streams remain
operational output rather than machine-readable documents.

## Recovery And Lifecycle

`devlegate status` shows the age of the worker's last observed stdout or stderr
output. The machine-local `.env` settings `WORKER_IDLE_WARNING_SECONDS` (default
300) and `WORKER_IDLE_RECOVERY_SECONDS` (default 600) must be positive, finite,
and ordered. The warning does not interrupt work. When the recovery threshold
is reached, the owner can retire a still-live worker only if its exact ownership
is proven and it has no active owned child processes. Output silence alone does
not identify the cause of the stall.

After proven retirement, ordinary interrupted-worker recovery can resume the
ticket with its current repository changes and record the previous attempt as
`worker_stalled`. The usual RESUME prompt adds a short reason for the
interruption. If recovery cannot prove ownership or retirement after a service
restart, it blocks admission rather than starting a second worker. Check status
and the previous execution's log before taking recovery action.

A mutation admission timeout is a coordination wait, not a maximum response time. A
request still queued at expiry is removed and reported not admitted. A published
admission result is returned; a claimed request without a published result has
an unknown outcome and is not cancelled.

Read-only [inspection](inspect.md) serves committed ticket and execution
reads independently of the mutation owner, including eligible opt-in saved
prompts. Workspace reads use the independent bounded route, including during worker
supervision. A timed-out read has no mutation outcome to reconcile.
Published status remains available independently of the owner queue.

At the low-level IPC boundary, a client that retains the original request ID and
semantics can replay that identity after service availability. Matching receipts
coalesce admission; they do not prove completion of later effects. Most mutable
stock CLI commands generate request IDs automatically, so repeating a CLI
invocation is a new request, not a same-ID replay. After an uncertain result,
inspect current status and the exact ticket/execution before choosing an explicit
follow-up. A new invocation can request additional effects and is not an
exactly-once guarantee. For reset-specific replay, follow the
[reset contract](reset.md).

Missing receipts do not prove absence of an effect: drop and force
retry can persist Git evidence first. SQLite write uncertainty requires restart;
transport loss and unverified remote results also require fresh evidence rather
than an assumption of exactly-once effects.

Use explicit commands when an operation needs operator intent. Set `TICKET_ID`
to the ticket's exact ID, then choose the appropriate command:

```sh
devlegate retry "$TICKET_ID"
devlegate drop "$TICKET_ID"
```

`retry` requests a new attempt after a failed execution. `drop` retires a
blocked execution only when its exact execution record, checkpoint, report, and
absent worker ownership are proven; it preserves the record and does not rewrite the
ticket. The service automatically resumes a proved same-base checkpoint and
transfers an eligible checkpoint when the product advances linearly. It can
fast-forward the clean local product checkout, retain the old checkpoint, and
replace the exact owned execution ref under its recorded lease. It then runs
worker validation before returning the ticket for review. Reviewed requeues
likewise carry their original review into the next worker. Check status for
the current blocker; network failures retry at the normal polling interval.

`reconcile authorize-product TICKET --execution EXECUTION --to COMMIT` is for
an intentional product lineage change the automatic policy does not authorize:
a proven same-parent replacement or a non-linear descendant. First verify the
change and synchronize the clean product checkout to that exact remote commit.
Use the pending execution ID and full target commit ID shown in `status`. The
decision includes replacing the execution's proven published ref if necessary.
It does not allow unrelated history, unproved ownership, or a stale selection.
`reconcile control --from LOCAL --to REMOTE` separately acknowledges an exact
external control-history rewrite.

If an active or REWORK transfer reports a conflict, edit source files only
at the candidate path named in status or the service log. Then confirm the
exact edits with `devlegate reconcile resolve "$TICKET_ID"
/absolute/candidate/path` (on one line). Confirmation records the decision;
status shows whether the owner completed the handoff or found another blocker.
Restart retains a waiting conflict. If the product advances again, status may
ask for a decision about the stale edited candidate instead of carrying those
edits onto a different target. Do not rebase, reset, or force-push the
execution checkout to finish the handoff. Source-only confirmation cannot select
a gitlink commit. To discard a waiting transfer, use `devlegate reset "$TICKET_ID"`
before installation, if the owner can still prove the exact source is safe to
retire. If a human resolution already installed but the product advanced before
validation could launch, reset can instead retire that settled generation while
retaining its checkpoint. A refusal preserves the checkpoint and candidate. See the
[transfer contract](implementation-transfer.md) for the clean upgrade boundary.

| Situation | Previous operator surface | Current action |
| --- | --- | --- |
| Clean transfer or REWORK | Automatic; manual stage commands also exposed | None. Check `status` or `inspect` for progress. |
| Restart or interrupted transfer | Automatic replay; a manual resume command also exposed | None for proved replay. Explicit `retry` releases an operator-abort hold. An unproven pre-worker workspace stays blocked; only exact current generation receipts drive bound preparation and replay. |
| Transfer conflict | Source edits, then the candidate-confirmation form of resume | Source edits, then one `reconcile resolve` against the displayed candidate. |
| Exceptional product or control lineage | Manual transfer with optional published rewrite authority; separate control acknowledgement | One exact product authorization after synchronization, or one exact control acknowledgement. |

These commands acknowledge recorded decisions, not completed effects. Use
`status` to see the result. `retry`, `reset`, `drop`, and force forms retain
their separate intent and safety checks.

`devlegate stop --force` is the only lifecycle command that persists an
execution-scoped manual-retry barrier. It records explicit operator intent for
the active execution before interrupting its worker. Ordinary `stop`,
`restart`, service shutdown, external systemd or WSL shutdown, and process loss
do not create that barrier. Safe automatic continuation remains conditional on
proven ownership, provenance, generation, and workspace identity; a normal
worker failure is not automatically retried.

Tickets normally move through:

```text
backlog -> todo -> review -> accepted -> done
```

Only eligible `todo` work is selected. Completed worker results enter review;
accepted work is integrated only after the acceptance boundary is satisfied.
For rework, the Reviewer publishes immutable feedback at
`reviews/<ticket-id>/<execution-id>.md` beginning with `# REWORK` and moves the
unchanged ticket from review to todo, optionally through
backlog. Devlegate binds only that reviewed execution's exact artifact and injects
it over worker stdin. Missing, mutable, conflicting, stale, or
mismatched artifacts block worker launch regardless of marker history. After the
review is published, an unadmitted ticket may move between todo and backlog
repeatedly. Each move must preserve the ticket blob, but can share a commit with
independent ticket moves. These scheduling commits do not replace the original
review. If an old pending REWORK has no valid artifact, Devlegate does not infer
feedback or start it as FRESH. Stop the service, preserve and inspect its workspace
and evidence, then explicitly dispose of that pending generation outside the
runtime before publishing a new, fully attributed review disposition.

### Reopening completed implementation work

An authorized curator can reopen an ordinary implementation ticket from a
separate checkout of the canonical control branch. Fast-forward to the published
tip, then move the one canonical file from `done` to `todo` in a single commit.
The same commit can replace the specification with valid metadata and a new body,
or keep it unchanged:

```sh
git pull --ff-only
git mv kanban/done/TASK-123.md kanban/todo/TASK-123.md
# Optionally edit kanban/todo/TASK-123.md here.
git add kanban/todo/TASK-123.md
git commit -m "Reopen TASK-123 for follow-up implementation"
git push origin devlegate/control
```

Use the project's configured paths and control branch. The owner validates the
graph, settles any proven prior workspace retirement, and admits FRESH work at
the current eligible product HEAD. The former integration, execution reports,
reviews, and ticket blackboard remain in place. The new execution gets its own
review and acceptance. Editing a done ticket in place, deleting and re-adding it
in separate commits, reset, and moving an abandoned or abandonment-analysis
ticket do not reopen it.

Already completed dependents stay done. A dependent not yet admitted waits until
the reopened prerequisite is done again. Existing admission and publication
safety checks still apply to work already bound; reopening does not cancel its
worker. Start a new log follower if an earlier one already ended at done.

### Editing a ticket

Edit the canonical Markdown at its existing path on `devlegate/control`, commit
and push normally. Git records the change; there is no amendment command. The
ticket parser and dependency graph still apply.

For example, in a checkout of the control branch:

```sh
git switch devlegate/control
${EDITOR:-vi} kanban/backlog/TASK-123.md
git add kanban/backlog/TASK-123.md
git commit -m "Amend TASK-123 requirements"
git push origin devlegate/control
```

| Ticket state | Edit policy |
| --- | --- |
| backlog | Edit at the same path. |
| todo, not yet bound | Edit at the same path; the next fresh admission uses it. |
| todo, worker bound | The worker retains B0; the committed B1 is deferred to review. |
| review | Move the unchanged blob to backlog before editing in a separate commit. |
| accepted, done, abandoned | Protected. |

For a running worker, keep its ticket continuously at the same todo path: deleting
or moving it and later recreating it is not an amendment and blocks publication
of that execution. Let the worker finish. Its checkpoint C0 and report remain evidence
of B0; the review ticket contains B1. The Reviewer evaluates C0 against B1, using
B0 and the change as context. Publish `# ACCEPT` feedback with the move to
accepted when B1 differs from B0, or `# REWORK` feedback with the unchanged move
to todo. Both artifacts belong at `reviews/<ticket-id>/<execution-id>.md`; the
publication boundary binds the review to the report and current ticket. Rework
starts a distinct execution and can retain C0. If REWORK of B0 has already been
published, defer the unchanged ticket to backlog with that artifact, commit the
backlog amendment separately, then move the unchanged B1 blob to todo:

```sh
git switch devlegate/control
git mv kanban/review/TASK-123.md kanban/backlog/TASK-123.md
git add reviews/TASK-123/EXECUTION-ID.md
git commit -m "Defer reviewed TASK-123"
${EDITOR:-vi} kanban/backlog/TASK-123.md
git add kanban/backlog/TASK-123.md
git commit -m "Amend TASK-123 requirements"
git mv kanban/backlog/TASK-123.md kanban/todo/TASK-123.md
git commit -m "Schedule amended TASK-123"
git push origin devlegate/control
```

The next execution is bound to B1 and receives the B0 review as historical
context, not as a review of B1. It can reuse the verified C0 workspace; its own
checkpoint requires independent review against B1. If resource ownership cannot
be proven, resolve the reported condition or explicitly reset rather than deleting
the workspace or its refs.

An explicit `devlegate reset TASK-XXX` is different: it discards continuation
rights and retires only proven resources to start fresh, while retaining historical
evidence. An amendment does not automatically reset a worker. See
[reset and recovery](reset.md).

## Decommissioning

Remove one project registration without deleting its repository or evidence:

```sh
devlegate project remove @my-project
```

This stops the owning runtime, removes only a verified managed systemd unit when
present, verifies authority is gone, and removes the alias last. Re-register it
later with `project alias`. Host policy removal is separate and requires an
empty registry:

```sh
devlegate host uninstall
```

Neither command removes the software artifact, invokes a package manager, or
deletes retained project runtime evidence.
