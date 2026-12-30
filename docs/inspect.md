# Read-only object inspection

Set `TICKET_ID` to the ticket's exact ID and `EXECUTION_ID` to the full execution
ID before running the corresponding command:

```sh
devlegate inspect ticket "$TICKET_ID" --json
devlegate inspect execution "$EXECUTION_ID" --json
devlegate inspect workspace "$TICKET_ID" --json
devlegate inspect service --request-id "$REQUEST_ID" --json
devlegate status --json
```

The object type selects a versioned schema. Normal `--json` and `--yaml` output
conventions apply. Inspection uses authenticated read-only IPC to the
existing service. Ticket, execution and workspace reads run independently of
mutation-owner scheduling and worker supervision, including retry.
Contention, drain, shutdown and timeouts are reported as observation failures.
Inspection does not start a service, launch a worker, or refresh the published
status view.
Ticket/execution/workspace IPC `inspect` requires `object_type` and an exact `object_id`.
Execution inspection supports the optional boolean `include_prompt`. Ticket
inspection accepts boolean `exact`, selected by `--exact`, for an independent
Git observation of original text and path history.
Inspection is never mutation permission, a reset authorization, or a cleanup
request. Every successful result has `informational: true` and
`mutation_authorized: false`.

Execution and exact ticket inspection use `devlegate.inspect-<type>.v2`. Each envelope
has `object_type`, `object_id`, `observation`, and `blockers`. Missing or ambiguous
canonical objects are errors. Unavailable independent evidence is explicitly
`unknown` or `unproven` and has blockers; it is never inferred from matching
names, paths, or SHAs.

## Exact request lookup

Ordinary mutable CLI commands print their exact request ID and a lookup command
to stderr before sending. The command preserves and shell-quotes a selected
nondefault `--env`. Retain that token if a response is lost:

```sh
devlegate inspect service --request-id "$REQUEST_ID"
```

This route uses `devlegate.inspect-request.v1`. Its IPC payload is
`{"object_type": "service", "request_id": "R"}`. Request IDs contain 1..256 ASCII
letters, digits, underscores, hyphens or dots. The response has `request_id`,
`receipt`, `live_progress`, `samples_atomic: false`, and, for a live IPC sample,
`instance_id`. Receipt evidence and live progress are separate observations.
The human table and JSON/YAML preserve this distinction.
When present, `receipt.execution_id` is the request's bound target execution;
for retry it is the selected failed execution, not proof of a new worker attempt.
Live progress also reports the bounded response-waiter count, a stable admission
reason for settled errors, and the process-local canonical intent request ID.
The latter attributes RESET transport joins; it is not RESET's native operation ID.

`receipt.certainty: committed_admission` means that exact retained request has
committed admission evidence. It does **not** prove dispatch, worker start or
completion. Missing, malformed or unavailable receipt evidence yields `unknown`;
pre-receipt effects may exist. Live progress can be queued, claimed, admitted,
settled with error, not observed, or unavailable. Neither not-observed progress nor
a different live instance proves that the original request was never admitted.

The lookup remains independent of the mutation owner lock. When IPC is unavailable,
the CLI performs a read-only selected-receipt lookup in the existing store and
reports live progress unavailable. It never starts a service, creates state,
enqueues, retries or dispatches a command. An ordinary retained receipt is not a
dispatch grant after reopen. No request inventory, opaque grant, prompt or
credential is exposed. Inspect the specific domain's evidence before deciding
whether to authorize a fresh mutation; an ambiguous command is not safely retried
merely because this lookup cannot find its receipt.

Lifecycle and RESET acknowledgements use their own canonical domain identities,
not ordinary mutable receipts. Their pre-send diagnostics identify the transport
request and direct the operator to `devlegate service status` with the same
configuration (or identify the exact selected socket). Do not interpret absence
from ordinary request receipts as proof that a lifecycle or RESET was not admitted.
Use the existing exact lifecycle outcome/retirement and RESET operation evidence.

Mutable owner admission waits at most five monotonic seconds to claim an intent:
eight distinct unclaimed intents and eight simultaneous response waiters per
intent. Joining does not renew the original deadline. Queue-full and expiry
before claim are definite refusals; a claimed command without committed evidence
can be unknown. The mutable client allows seven seconds per response delivery;
read-only calls retain their independent two-second budget. A lost-response
retransmission can only join existing exact evidence, never enqueue a new intent
in a replacement owner. None of these budgets promises operation completion.

## Ticket

Ordinary ticket inspection uses `devlegate.inspect-ticket.v3`. Its observation
contains `control_head`, `freshness` (`current`, `unknown`, or `initializing`),
`resolution` (`resolved`, `missing`, `ambiguous`, `malformed`, or `unknown`),
and the observed claims in `entries`. A resolved ticket includes its normalized
`body`, state, title, type, path, blob, and direct dependency resolutions. An
unknown latest observation can retain facts attributed to the last successful
control head. An initializing result has no successful observation. This read
does not launch Git or request an owner refresh; it does not establish remote
freshness or authorize mutation.

With `--exact`, the exact ticket ID resolves to one committed workflow path and state. The view
contains the immutable path/blob and text, state/title/type, direct dependency IDs,
and control commit and requested path history. `dependencies` resolves only those
direct IDs, with `resolution` of `resolved`, `missing`, `ambiguous`, or `malformed`,
and committed state/path/blob entries where available. Unresolved direct
dependencies are explicit blockers. Unrelated ticket bodies and the whole workflow
graph are not read. Scheduler validation still covers the entire workflow and
fails closed on invalid evidence. Working-tree edits do
not replace committed ticket content. This view reads committed evidence only
and does not require local workspace or remote availability.

Ticket reads run independently of mutation-owner admission and worker polling.
The exact read captures one verified canonical control revision; ordinary advancement
after capture does not invalidate that older attributed immutable result.
Reset, transfer/rework conflict and working-copy annotations are not part of this
committed observation. Use `status`
for the separately published runtime plan (including a waiting conflict candidate)
and reset progress. These diagnostics may be older than lifecycle identity and
never authorize a mutation or replace mutation-time identity checks.

Hosted status exposes `plan` as the owner's last actual scheduling decision,
including the Git observations on which it was based; it can be null before a
decision and is not a fresh admission proof. `integration` separately identifies
an accepted ticket whose integration is in progress, or is null. Workflow counts
and eligibility are attributed independently by `workflow_observation` and do
not imply that the owner can currently admit work.

The human view separates the current committed ticket and its text from control
HEAD and path history. It summarizes direct dependencies and their committed
evidence. Path history lists commits affecting the requested ticket paths, not
necessarily verified state transitions. Long ticket text is shown separately,
with terminal control characters escaped.

## Execution

Only the full execution ID resolves. Ticket IDs, branch names, SHA prefixes, and
the runtime's latest execution cursor are not substitutes. Duplicate IDs across
tickets and report/path identity mismatches are refused. The view includes the
exact canonical report, its path/blob/publication, review and provenance. Checkpoint,
base and admission identity are recorded once, inside `report`. The checkpoint
artifact's path/blob and digest proof state are returned without repeating its text.
The report's worker claim contains report text once. There is no artifact-version
enumeration or chronology calculation across other attempts.
Publication and review proofs use the existing lifecycle attribution rules.

Execution reads capture one verified canonical control revision and detached
read inputs. `control_head` attributes all committed fields to that exact SHA;
advancement or same-ticket reopening after capture does not invalidate the result
or mix in a newer report, review or generation. Missing or malformed requested
evidence never selects an older report. Committed report and review facts do not
require a live workspace or local resource intent.

Exact-path immutable history proofs refuse changed or unproven report/review
evidence. For absent feedback, a single exact-path history existence probe
distinguishes never-published from deleted feedback without reading old text.
Use workspace inspection and status for separately attributed live observations.
Ordinary execution inspection does not read local generation intent, prompt
journals, prompt metadata, or logs. The committed report and
independently verified prompt remain inspectable during worker supervision. An
active execution without a committed report has no execution inspection result.
This view does not contact the remote or claim remote continuity.

Use `devlegate logs execution "$EXECUTION_ID"` for execution logs.

Only explicit `--prompt` / `include_prompt=true` initiates local generation intent
and journal reads, component validation and prior-review proof. It adds
`worker_prompt`, describing availability and, when validated, SHA-256, directive,
delivery, component/provenance summaries and the exact retained text:

```sh
devlegate inspect execution "$EXECUTION_ID" --prompt --json
```

The opt-in is execution-only. JSON and YAML preserve the saved UTF-8 text in
`observation.worker_prompt.text`; human output escapes terminal controls. Treat
opt-in output as private. The independent read checks identity, admission and
applicable review bindings, SHA-256, and any saved component manifest. The saved assignment
must match the admitted control ticket, and the project component must match the
execution's independently recorded product admission, even when that admission
has no worker documents. Older journals without a project key require independent
generation intent evidence. Exact text requires independently proved admission
and a validated component manifest. A journal without a component manifest can
show metadata, but its text is unavailable: a mutable owner-recorded digest is
not independent proof. Missing or mismatched relational generation authorization or other required
prompt proof refuses the optional prompt without hiding the committed report or
review. Manifest-bearing current and historical prompts remain retrievable when
their proofs suffice, without a live workspace.
Missing, unsafe, unproven or oversized evidence is diagnosed without substituting
or truncating text. If the prompt and the committed view together exceed the IPC
limit, the view reports the refusal alongside the prompt metadata.

`constructed` means the journal does not record successful stdin delivery;
`sent` means the local worker adapter recorded a successful stdin write. Neither
proves provider receipt or the full context used by the model. The journal and
log are local diagnostics, separate from committed execution evidence.

## Workspace

See [the local workspace observation schema](clean-preview.md).
`devlegate.inspect-workspace.v3` returns only the exact requested ticket and
configured local path/registration/ref/HEAD, lock, administrative and dirty-state
observations, actionable unknown/conflict reasons, and separately attributed
published owner progress. Absent and unavailable are distinct. Recognized current
topology is not historical custody or mutation eligibility. There is no public
digest, authority serialization, report/review inventory or remote observation.
Idle recognized workspaces have useful local status; published active workers,
unsafe configuration, concurrent changes and budgets leave explicit unknowns or
refuse. Human/JSON/YAML views share this contract. Inspection is never a
precondition for [reset](reset.md).

## Status

`status` is the public project/service/active-operation diagnostic path. It adds
request-time service identity and lifecycle readiness to independently published
`owner_progress` and committed workflow facts, with associated `reset` progress when
present. Hosted `diagnostics` is unavailable because guarded working observations
are not collected for display. An owner-published blocked plan exits one; an
otherwise successful informational response exits zero even when workflow facts
are initializing or their latest observation is unknown. IPC readiness precedes
the first scheduling observation, so `plan` can be null on a ready service.
Hosted status performs no Git work or owner queue admission.
Its `execution` identity and stage are copied from the same published
`owner_progress` sample and carry `source: owner_progress`; they are not a
fresh guarded observation. The separately published plan may be older.
Completed lifecycle publication invalidates its prior admission plan and reports
a known failed-execution retry hold when applicable. `reconciliation` carries the
durable operation's progress, or null, from the same SQL snapshot as committed
facts and `integration`; it is not a new working/ref proof. These operational
fields remain separate from the owner progress sample and its observations.
Internal lifecycle identity continues to use `ping`.
Hosted machine status includes `workflow_observation` with `control_head`,
`freshness` and graph `diagnostics` from one committed-facts read. Its ticket
counts are null when no valid graph is available; an unknown latest observation
may retain facts attributed to the last successful control head. The `eligible`
list contains graph-runnable tickets, in workflow order, and does not assert
operational admission or retry authorization. Counts and ticket lists are null
when the graph is unavailable or invalid; `blocked` remains unavailable.
Guarded plans and cleanup inventory retain their separate operational boundaries.
Published worker idle ages use integer seconds in JSON and
YAML. Human output escapes terminal controls; machine formats preserve the same
semantic data without invoking human renderers.

## Read-only boundary

All Git inspection reuses the proven no-optional-locks/no-lazy-fetch observation
runner. Workspace status checks use the existing filter preflight. Opt-in prompt
generation intent reads do not run workspace status. No hooks,
conversion filters, fetch, index refresh,
SQLite write, or worktree/ref mutation is part of inspection. Hosted status uses
the existing published snapshot without owner admission. Ticket, execution and workspace
queries share at most two independent read slots,
output limits, cancellation/shutdown handling and the existing 1.75 s overall
deadline; overload or expired reads are refused. They do not occupy the owner
observation slot. Immutable evidence remains attributed to its captured revision;
local workspace coordinates are bracketed for changes. The worker poll gives
pending reset priority over the remaining inventory observations. `workspace ls`
and `workspace prune`
without `--apply` report that the inventory cannot be safely scanned during worker
supervision; use `inspect workspace ID` for the partial view.

Install matching CLI and service artifacts at the
[quiescent upgrade boundary](DEVELOPMENT.md#lifecycle-outcomes-and-quiescent-upgrade).
Preserve actual WIP, immutable reports/reviews, journals and generation intents.
Before scheduling, require a fresh ready ping, published status and attributed
ticket and exact execution reads, including an eligible opt-in prompt.
No migration or mixed-version protocol is supported.
