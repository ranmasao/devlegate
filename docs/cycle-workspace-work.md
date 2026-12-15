# Cycle workspace replacement — implementation WIP

This work is incomplete and is not an integrable release slice yet. Advanced-base
admission/installation currently refuses before granting a generation owner.
It must be adapted to operation-scoped intent over the existing cycle workspace
before release. This is implementation continuation, not a new architecture
decision or a supported removal of advanced-base behavior.

## Implemented authority

Fresh schema 15 retains one `resource_intent` row per `cycle_id`, recording the
first materialization intent, and one `resource_custody` row for that workspace.
`resource_admission` and the custody `pending` state no longer exist. Ordinary
execution admission only inserts `execution` and updates the existing cycle's
latest execution. It does not insert or settle workspace authorization/custody.
No topology or endpoint snapshot is written for ordinary continuation.

The immutable first-materialization token selects
`devlegate/work/<ticket>/<token>` and `work/<ticket>/<token>`. Native unique
constraints retain slot nonreuse after release. The first execution and cycle
are relationally bound; a matching name or commit cannot admit another cycle.
Older schema versions are refused, with no conversion path.

Execution permissions come from existing cycle/execution relations. Worker
admission remains execution-scoped. Independent worker/checkpoint journals live
under `bindings/<workspace-token>/<sha256(execution-id)>`; their records also
carry the exact execution ID. Reports retain distinct execution, validation and
candidate associations even when the workspace token and checkpoint are equal.
Historical attribution is read through the requested execution, not whichever
execution most recently used the workspace.

Ordinary continuation validates prior worker retirement and the applicable clean
reviewed-source or permissive retry-WIP policy without a custody transaction.
Missing source resources refuse. The open-cycle zero-delta retirement producer
and its absent-source reconstruction consumer are removed: zero delta alone
cannot retire an open cycle's workspace. The old schema's already-released
zero-delta state is not a supported active format in schema 15.

Candidate schema readers use execution/cycle membership rather than an
execution-specific resource-admission link. DONE cleanup binds the actual cycle
slot. Replaying a released DONE workspace checks exact native absence; a foreign
occupant refuses. REOPEN acquires a different slot and preserves historical
reports and independently accepted product delivery.

## Required continuation

- Replace advanced-base generation reservation/install consumers with
  independently necessary operation intent, exact source execution/target,
  settlement and replay over this cycle workspace. The store currently refuses
  these routes explicitly; the old installation/custody schema is gone.
- Finish affected RESET/DROP/ABANDONMENT, cleanup inventory, inspection and other
  consumers still assuming ticket-only paths or generation ownership. Keep
  operation-specific disposal authority and independent evidence retirement.
- Replace remaining obsolete generation fixtures/tests and historical current
  documentation after adapting their valid behavior regressions. Existing
  authorization-store tests still include the retired reservation protocol and
  are not a passing focused suite for schema 15.
- Complete zero-delta advanced-target retry, installation/conflict/recovery,
  IPC/process and packaging validation, then the whole focused acceptance set.

## Ordinary-route effect sample

Reproduce using:

```sh
./dev test tests/test_rework_handoff.py::test_reviewed_route_effect_measurement -q -s --tb=short
```

This instruments the same two-prior-execution fixture as the historical
schema-14 sample in `same-base-workspaces.md`. The worker result is supplied at
the supervisor seam; separate actual-worker regressions exercise three
executions, initialized submodules, ignored artifacts and ACCEPT/DONE cleanup.
Startup and background costs are excluded, not separately measured. Remotes are
local disposable repositories; these timings do not establish hosted latency.
Schema-14 figures below are retained historical evidence, not a baseline
rerun in this session. This is not a completed replacement performance claim.

| Observation | Schema 14 unchanged / changed H | Schema 15 unchanged / changed H |
| --- | ---: | ---: |
| Git commands | 319 / 339 | 308 / 328 |
| Remote read | 14 / 13 | 13 / 12 |
| Remote write | 1 / 2 | 1 / 2 |
| Local mutation (including fetch) | 9 / 10 | 9 / 10 |
| Local read | 295 / 314 | 285 / 304 |
| SQLite connections read-only:writable | 326:17 / 335:18 | 274:16 / 277:17 |
| Schema validations | 336 / 346 | 283 / 287 |
| Changed rows including triggers | 35 / 38 | 30 / 33 |
| Python fsync calls | 21 / 21 | 20 / 20 |
| Elapsed seconds | 3.112 / 3.227 | 2.928 / 2.432 |

Actual modifying Git arguments in the schema-15 sample: both routes execute
`fetch --prune origin devlegate/control` twice, `fetch --prune origin main` four
times and `add -A` twice. Both commit and push their control lifecycle once;
changed H additionally commits its technical checkpoint and creates its candidate
using `push --force-with-lease=<candidate-ref>: origin <H>:<candidate-ref>`.
Unchanged H does not push a candidate. Neither route adds/removes a worktree,
checks out/resets, updates a submodule, explicitly updates a ref, or creates
transfer metadata or independent pins. Both add the five execution-scoped
worker/checkpoint/retirement records, a report and the review ticket; changed H
also adds its worker source file. Native Git/SQLite fsyncs are not counted by
the Python fsync instrumentation.
Evidence parent directories are synced when actually created; an ordinary new
execution does not resync the already-existing workspace evidence parent.

Remote reads are `ls-remote origin <candidate-ref>` ten times for unchanged H;
changed H reads the prior candidate three times and its new candidate six times.
Both read control twice and main once. Removing fresh workspace planning for an
ordinary execution removes its remote work-branch absence observation. Remaining
candidate reads protect publication and source availability through inherited
boundaries; they are not new custody effects.

Schema-15 SQL execute verbs, unchanged/changed H: PRAGMA 907/922, SELECT 1314/1334,
BEGIN 143/145, INSERT 14/15, DELETE 2/2, WITH 5/5, UPDATE 13/15. Trace verbs:
PRAGMA 295/300, SELECT 1314/1334, BEGIN 143/145, COMMIT 21/22, INSERT 20/22,
DELETE 2/2, WITH 5/5, UPDATE 15/21, ROLLBACK 1/1. Before-trace connection setup
executes busy_timeout and foreign_keys 290/294 times each, journal_mode and
synchronous 16/17 times each. Trace callbacks include trigger effects; these
counts are not independent durable transaction counts.

Concrete remaining duplicate chains in this sample: reviewed continuation checks
product and control twice, including two product fetches; `_require_report_source`
causes eight/seven candidate endpoint pairs; `_published_report` rereads its
immutable report six/five times; `_observe_local` repeats common-dir, endpoint and
topology checks seven/nine times. Worktree lists total 15/17. These still need
responsibility/lifetime review; no generic proof cache or connection framework
has been introduced.
