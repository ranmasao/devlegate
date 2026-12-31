# Human table layout

The shared output functions serve the CLI and source native-install helper. Grids cover active and
failed executions, repositories, eligible, blocked, review and accepted tickets,
and preflight checks. Key/value tables cover lifecycle, reconciliation, ready
state, repository diagnostics, dirty details and summary, ticket storage, next
runnable, and control diagnostics. Status and check tests in test_output.py and
test_status_projection.py exercise these paths. Runtime plan and other CLI output are
plain text, not tables. JSON and YAML go through render_machine and their data
and IPC schemas are independent of table layout.

Native-install renders its existing fleet evidence at the display boundary:
ordinary successful preflight is silent; ordinary blocked preflight shows only
attributed blockers and actionable context for affected registrations. Explicit
`--plan` adds comparative registration rows, with full-path, reader, phase,
manager and action details only for blocked registrations.
Below 80 columns, labeled registration rows replace the
four-column summary. Redirected output uses the terminal-size environment or a
100-column fallback, so wrapping does not depend on a TTY. Details and blockers
use labeled standalone lines with wrapped prose, not padded grids. Exact paths,
hashes and other indivisible tokens may overflow only on those attributed lines,
rather than widening surrounding borders or ordinary text. Its explicit
`--plan --json` output and retained restart-inventory JSONL are independent of
the human layout. Diagnostic/model changes must update this projection and the
native-install output-route regressions together.

Continuation lines are part of the same logical row (borders omitted):

    Ticket | Title
    -------+------------------------
    <id>   | a long execution title
           | with a continuation

On a TTY the renderer subtracts three cells per column plus one for the frame.
Title, reason, detail and description are word-wrapped by default; callers can
select explicit column policies and a presentation width. Other grid columns are
fixed. Key/value labels are fixed and values wrap at spaces. Tokens are never
split or truncated, so IDs, hashes, URLs, refs and paths stay intact. Wrappable
columns have a 12-cell preferred minimum, raised to the longest token. If these
minimum widths plus the frame exceed the terminal, the complete table overflows
instead of misrepresenting values. Non-TTY output keeps natural widths and does
not automatically wrap; explicit newlines still create continuation lines.

Allocation scores the sum of logical row heights (maximum cell height in each
row), then the weighted shrink penalty, then favors earlier columns. A greedy
one-cell reduction and pairwise exchanges jointly consider all rows; this is a
bounded heuristic, not an optimal solver. At most 256 reductions after a coarse
proportional reduction and 256 exchange rounds are performed. Each exchange
round evaluates at most N squared candidates, each scanning all cells, so very
large grids can still cost more than ordinary status tables. Candidate cell
heights are cached; the iteration bounds do not impose a fixed runtime limit.

Display width counts characters with a nonzero Unicode combining class as zero,
East Asian wide/fullwidth characters as two, and all others as one. This is a
bounded approximation: combining marks with class zero, variation selectors,
emoji sequences, and terminal-specific ambiguous widths can differ from the
terminal's actual rendering. Format controls, including zero-width joiners, are
escaped before measurement, so joined emoji are deliberately shown separately.
Control characters, including ANSI escapes, are shown as escaped text rather
than interpreted. Tabs and carriage returns are escaped; newlines are structural.
Table headings are not constrained by the grid width. There is no fixed 23-cell
title width: TTY titles use the allocated space and pipes retain natural width.

Hosted default status projects the separately attributed owner progress, committed
workflow and last owner decision into semantic summaries. It uses these shared
grids as its primary representation (redirected status uses a 100-cell presentation
budget with the same shared width allocation as a terminal). Repository cells
stack local branch/hash and remote ref/hash; equal complete observed local/remote
Git identities share one hash and a `synced` label, independently of clean/dirty
tree state. Unknown or different identities remain explicit; different full
hashes with the same displayed prefix use exact details rather than appearing
equal. Tracking refs remain visible, including unusual or unknown tracking.
Execution cells stack observed state,
stage and abbreviated ID. Explicit wrapping policies preserve one logical row per
item, with aligned columns and continuation lines. Workflow counts have their own
compact single-row table under state headers.

If indivisible tokens prevent a hosted grid from fitting, only the exceptional
tokens move to standalone details, keyed by a `[D1]`-style marker in the cell and
the logical row number and column in the detail label. The remaining comparative
table stays bounded. Exact tokens can exceed the budget on these detail lines;
they are never split or silently truncated. Only truly tiny terminals (under 40
cells, or unable to hold even the column headers) fall back to explicitly labeled
row details. Execution IDs and repository
hashes are explicitly labeled abbreviated; titles remain complete. This
status-local policy does not change other commands' natural-width pipe output.

Default hosted status is an operator summary. The service line combines version,
lifecycle/readiness, worker count and PID. `owned/observed` rows describe matching
owner-published evidence, not an independent fresh ownership proof; titles are
observed workflow context, not exact admitted specifications. Routine matching
source/title explanations, instance IDs (available in machine output), zero
counts and the intentional omission of guarded diagnostics are suppressed.
Missing/conflicting attribution or title context, stale/unknown graph samples,
actual diagnostic failures, worker warnings, lifecycle transitions and blockers
remain explicit. A current graph at the same full control identity as owner
progress omits the duplicate hash while retaining separate-sample attribution.
Known routine last decisions are omitted only when they repeat attributable
current work or normal idle at matching repository/graph identities. Other last
decisions remain labeled historical, never dispatch.

Reproduce the realistic idle/occupied samples (including the release/0.5.8 and
devlegate/control repositories) with:

```sh
./dev test tests/test_hosted_status_output.py::test_hosted_comparative_collections --basetemp=.pytest_cache/status-samples
```

Each parametrized test writes `status.txt` beneath that temporary directory for
80/120/160-cell real pseudo-TTY output and redirected output. No operator state is
used. Exceptional-token and synthetic multiple-execution cases are separate tests
in the same module.

Reproduce complete operator-summary transcripts for idle, busy, blocked,
unverified, stale, reconciliation and version-mismatch cases with:

```sh
./dev test -q tests/test_hosted_status_output.py::test_hosted_operator_samples --basetemp=.pytest_cache/operator-samples
```

The test writes all 28 full transcripts to
`.pytest_cache/operator-samples/test_hosted_operator_samples0/`, named
`idle-80.txt`, `busy-120.txt`, `blocked-160.txt`, `stale-redirected.txt`, etc.
`transcripts.txt` contains the complete labeled set for sequential review.
Widths 80/120/160 use real pseudo-TTYs; redirected output uses the documented
100-cell budget. Repository hash prefixes reproduce the incident values; full
fixture hashes establish actual equality. These disposable IPC fixtures require
no installed service or operator state.
