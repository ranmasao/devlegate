# Human table layout

The shared output functions are used only by the CLI. Grids cover active and
failed executions, repositories, eligible, blocked, review and accepted tickets,
and preflight checks. Key/value tables cover lifecycle, reconciliation, ready
state, repository diagnostics, dirty details and summary, ticket storage, next
runnable, and control diagnostics. Status and check tests in test_output.py and
test_status_projection.py exercise these paths. Plan and other CLI output are
plain text, not tables. JSON and YAML go through render_machine and their data
and IPC schemas are independent of table layout.

Continuation lines are part of the same logical row (borders omitted):

    Ticket | Title
    -------+------------------------
    <id>   | a long execution title
           | with a continuation

On a TTY the renderer subtracts three cells per column plus one for the frame.
Title, reason, detail and description are word-wrapped; other grid columns are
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
grids when they fit (redirected status uses a 100-cell presentation budget).
If a hosted status grid cannot fit, its rows use labeled standalone details and
the same escaping, display-width and word-wrapping primitives. An indivisible
token may exceed the budget on a standalone continuation line; it never expands
the entire frame or loses bytes. Execution IDs and repository hashes in these
summaries are explicitly labeled abbreviated. Titles remain complete. This
status-local fallback does not change other commands' natural-width pipe output.
