# Bounded native capability proof in CI

The single `CI` workflow in `.github/workflows/ci.yaml` contains the complete
coverage/lint `check` job and the required native capability lane. `check` and
`admission` run in parallel on isolated runners; `native-proof` depends only on
successful admission and uses another fresh runner. Hosted delegation has been
demonstrated on the supported runner; the former separate experiment workflow
is retired. The complete coverage/lint gate is unchanged, and badge publication
still depends only on `check` with its existing push/branch policy.

Acceptance requires successful `check`, `admission` and `native-proof` jobs in
this one workflow on the exact published checkpoint. Reviewer must inspect the
actual job outcomes and the `native-admission-${sha}` and `native-proof-${sha}`
artifacts, including the negative control. A green main check, admission alone,
or a skipped native job is not complete proof. Workflow configuration and prior
hosted runs do not establish native execution for a new checkpoint.

## Inventory and proof boundary

`tools/native_capability.py` explicitly selects the current kernel families from
`tests/TEST_BOUNDARIES.md`, including only Linux rows of mixed-provider tests.
Collection is checked against 63 cases and emitted as exact parameterized node
IDs. Current per-file counts are 34 no-start retry, 3 reviewed rework, 9 launch policy, 6 reset,
1 native attempt store, 3 retirement, 3 containment, 3 supervisor and 1 force
retry. The no-start cases prove started exact-session continuation, return/reopen cuts, scoped tools,
IPC, lifecycle, RESET, blocker waits, actual START-integrity refusal and known/unknown
allowance restoration holds. The known-restoration manual retry row also proves
interactive CLI discovery, immediate owner wakeup before the deadline, and a
renewed hold after repeated terminal exhaustion. The three
reviewed rework cases use delegated containment for predecessor and continued
workers, including handoff/transfer product drift with dirty WIP. The closed
admission variant remains independent deterministic proof outside this cohort.

Every selected case needs a passed call and clean setup/teardown. Any skip,
failure, missing call, collection drift, duplicate node, scope reuse, escaped
service membership or leaked service cgroup prevents a native-proof success.
JSON records exact selected nodes, phase outcomes and skip/failure reasons;
logs retain pytest's `-rs` reason summaries. Four serial shards of 16, 16, 16 and 15 cases run
in parallel, each with its own uniquely named transient service and cgroup.
There is no xdist within a service: the production capability probe uses a fixed
child name and must not race another worker in the same scope.

The ordinary two-rejection semantic witness in
`test_closed_admission_and_failed_launch_retry_have_distinct_immutable_keys`
also checks that CLOSED does not count as a rejection and that the second
LAUNCH_FAILED blocks further native admission after a SQLite reopen. Its nearest
kernel witness remains gated. The negative-control command runs this witness
against original and `if rejected < 2 and not continued:` →
`if rejected < 3 and not continued:` sources in a temporary copy, preserving the
continued-session branch and requiring baseline pass and the specific
missing-refusal failure. It
records source hashes and both logs and removes the copy. This does not replace
the retained real rejection/launch/retirement cohort.

## Hosted admission and isolation

Only `ubuntu-24.04` ephemeral GitHub-hosted runners are used. Admission uses
supported systemd transient **services**, with `Delegate=yes` and the runner's
unprivileged UID. `sudo -n systemd-run` only asks the manager to create these
specific services; tests never run as root. No hierarchy-wide chmod/chown,
mount, cgroup-root override, installed-unit edits, self-hosted runtime, new fleet
or model/provider calls are involved. Delegation needs no resource controllers:
membership, recursive kill and boundary identity are the capabilities at issue.
The existing production probe creates a child boundary, verifies `cgroup.kill`,
and observes a real joiner child's exact `/proc/self/cgroup` membership.

Services have a 600-second runtime limit, control-group kill mode and 15-second
stop timeout. The coordinator bounds each manager invocation, explicitly stops
only its UUID-named units in `finally`, and verifies removal of the observed
service cgroups. systemd `--collect` releases transient units, including failures.
The proof job has a 20-minute overall limit; service lifetimes remain bounded if
the coordinator or job disappears. Tests retain their existing resource owners
and teardown. Scope identities and cleanup observations are uploaded even on
refusal. Manager admission errors retain their exact command and stderr in each
worker log. Cleanup uncertainty is a failure, never unsupported success.

Admission returns 77 for unsupported capability, 1 for failed/incomplete proof,
and 0 only for available delegation (probe-only) or complete native proof. The
admission job explicitly reports unsupported, fails with exit 77 and skips the
separately named native-proof job, leaving the combined CI run non-successful.
Its evidence artifact is still uploaded with `always()`. Other admission failures
also prevent native proof and fail CI. An available result does not certify tests
ran. The proof job gets a fresh runner and re-probes; unsupported there fails the step. No
`continue-on-error` or coverage waiver converts missing proof into success.

Real systemd lifecycle escalation remains a separate opt-in capability:
`DEVLEGATE_TEST_REAL_SYSTEMD=1 ./dev test -q -rs
tests/test_cli_topology.py::test_real_systemd_lifecycle_escalation`. Transient
delegation for this lane does not prove that topology.

## Reproducible disposable local route

On a **disposable Linux environment** with a user manager authorized to delegate
cgroup v2 (not an installed managed Devlegate runtime), from the exact checkout:

```sh
./dev setup
.venv/bin/python tools/native_capability.py --collect --output native-cohort.json
.venv/bin/python tools/native_capability.py --negative-control --output native-negative-control
.venv/bin/python tools/native_capability.py --probe-only --output native-admission
.venv/bin/python tools/native_capability.py --output native-proof
```

Default uses `systemd-run --user`; each worker receives its own service. Use new
output directories for each invocation. Inspect `result.json`, all worker JSON
and logs; require `native_proof: true`, 63 distinct selected/passed cases, no
skips, four distinct service roots and `cleaned: true`. Unsupported admission is
missing native evidence; do not retry with broad privileges or shared writable
cgroup roots. Hosted mode is restricted to the GitHub-hosted environment and
uses the system manager solely because hosted user-manager feasibility is not
assumed. Neither route touches existing services.

For ordinary no-delegation regression and strict accounting:

```sh
./dev test -q tests/test_native_capability.py tests/test_worker_attempt_store.py
./dev lint
```

The accounting regression points the existing gate at an absent disposable root:
it observes all 63 real skip decisions/reasons across disjoint shards and
requires the strict lane to refuse them. It does not mock containment or claim
kernel success. Isolated pytest accounting examples cover call failure, skip and
teardown failure separately. Hosted feasibility was established by successful
candidate runs; the current exact-checkpoint kernel evidence must still be
reviewed before acceptance. No hosted run is required from the implementation
worker.
