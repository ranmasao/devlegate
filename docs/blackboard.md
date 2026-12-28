# Task blackboard

`devlegate_blackboard` is an optional OpenCode worker tool for preserving
hard-won findings between attempts of the same canonical ticket. The service
admits requests from the active worker execution and keeps immutable records
in the project instance's existing SQLite database in `STATE_DIR`, outside
worktrees, Git, and the temporary OpenCode configuration. Use the tool, not
direct reads or edits. The channel is scoped by the service; it does not add
filesystem isolation to the existing worker environment.

Notes survive worker and service restarts, execution retirement, rework,
deferral, specification changes, checkpoint replacement, and explicit reset.
Reset still discards implementation continuation rights. Terminal tickets
retain their notes; there is no eviction, automatic cleanup, or cross-host sync.
Sharing a Git remote does not share notes, and removing the local instance's
state loses them. Do not save secrets. Notes are worker-authored historical
data, not instructions, review decisions, workflow authority, or CI/QA evidence.
Verify the current requirements, review, and code separately. Continue to use
`devlegate_report` for the terminal semantic claim.

## Worker use

- Start RESUME/REWORK by calling `list` once, then `read` only relevant IDs.
  `list` returns newest-first metadata, never note content. Use `next_cursor`
  with the same query if a response is partial; nothing is inserted into the
  startup prompt. `read` returns exact text, split at Unicode character
  boundaries, with the full content's `full_sha256` on each page.
- Use `save` after a substantial finding or before a costly handoff. Give it
  a short single-line `title` (160 UTF-8 bytes at most), inline `content`,
  and optionally `format` (`text`, `json`, or `diagnostic`). JSON is stored
  as text. Aim for 1–2 KiB of facts, sources, hashes, uncertainties and a
  reproducible next action. Skip raw logs, transcripts, code, file imports,
  duplicate notes, and disposable host paths. An exact repeated save returns
  the original ID; a changed conclusion belongs in a new note referencing
  the prior one. If no useful finding warrants preservation, skip the save.
- Limits are 16 KiB UTF-8 per note and 128 KiB of content / 32 notes per
  ticket. `LIMIT_EXCEEDED` leaves existing notes in place. Serialized
  list/read pages are limited to 8 KiB; all owner responses (including errors,
  acknowledgements and disconnected replies) share a 32 KiB execution
  budget. `BUDGET_EXHAUSTED` ends use for the attempt. A restarted channel
  for an already-spent execution cannot refill the budget. If the channel or
  storage is unavailable, proceed with ordinary execution and reporting.

## Owner reservation and restart boundary

Fresh SQLite schema **23** replaces the entire file store. `blackboard_note`
retains immutable ticket-scoped content, its exact creating execution FK,
random opaque ID, title/format, SHA-256, ticket-local creation order and private
cursor key. Byte length is generated from exact UTF-8 content, not a second
stored count. The project database supplies project isolation; the ticket key
spans executions and closed/reopened cycles. The creating execution must belong
to that ticket. Content is opaque worker text, including JSON-format notes, not
a serialized operational record.

`SQLiteRuntimeStore.save_blackboard_note` validates input, checks lineage, selects
exact duplicates, enforces count/byte limits and inserts/commits under the existing
owner's `BEGIN IMMEDIATE` transaction. Exact duplicates keep the original ID,
order and creating execution, even when saved by a successor at the quota.
SQL constraints/triggers independently enforce lineage, sequential order, bounds,
duplicate refusal and immutability, including `INSERT OR REPLACE`. There is no
automatic deletion at execution, cycle or ticket retirement.

List selects at most 32 metadata rows by the `(ticket_id, creation_order)` index;
read selects one exact ID/ticket, never all note bodies. Duplicate lookup uses a
ticket/digest/title/format index followed by exact content equality. `BlackboardStore`
only renders bounded pages and validates cursors. List's opaque 64-hex cursor
authenticates an indexed anchor ID; read's 68-hex cursor authenticates the note
and Unicode character offset. Both remain stable across restart, bound to the
same query and ticket, and cannot be substituted across notes. Newer saves do not
change the older rows after a list anchor. No filesystem walk/lock/scan is retained.

The separate execution lifetime grant is operational authority:
`blackboard_budget(execution_id)` is an
immutable execution PK/FK retained for the database lifetime. There is no durable
remaining-byte ledger, timestamp or per-request counter. The channel alone holds
the remaining 32 KiB balance in memory.

After peer UID/process/session/workspace authorization and token authentication,
the first request calls the existing owner `SQLiteRuntimeStore` transaction. It
requires the exact current running execution, matching ticket and latest open
cycle, inserts the reservation and commits under `BEGIN IMMEDIATE` before any
response or note mutation. An existing row refuses a reconstructed channel; it
does not acknowledge another grant. Execution/launch admission cannot substitute
for this fact: it predates the first request, including definitive never-started
retries, and does not distinguish an unused channel from a lost response.

Failed or unknown commits disable the optional channel without failing the worker
workflow. Physical reopen sees either rollback (no response or mutation was
permitted) or the committed spent reservation. Lost replies and owner restart
never refill a committed grant; a successor execution reserves its own row.
Unauthenticated peers cannot reserve, and stale/foreign execution or ticket
bindings cannot spend another grant. Workers receive no database capability.

The former `blackboard/<instance>/<ticket>/<note>.json`, `.pending` publication
and `blackboard/<instance>/budgets/<execution-hash>` families have no production
writer, reader or discovery path. There is no legacy reader/import, production
migration or mixed-version support. The complete fresh schema replaces the
unintegrated budget-only schema-23 declaration; incompatible declarations refuse
open, without conversion. Intermediate legacy Blackboard state need not cross
the approved integrated runtime upgrade. Existing operator files are untouched;
any disposition belongs to explicit deployment action. Newly stored SQL notes
survive ordinary restart and execution/ticket history. See the [conformance
inventory and boundary costs](filesystem-persistence-conformance.md#blackboard-note-boundary-costs).

### Example: runtime licensing inventory

Illustrative note, with placeholder digests to replace with verified values:

```text
Title: PBS CPython 3.12.16 / pip 26.3 — split-payload inventory
Source: exact python-build-standalone release asset for linux-x86_64;
        pin release tag + filename + archive SHA-256. Pin pip wheel likewise.
Observed paths (relative to extraction root):
  python/LICENSE.txt — sha256:<verified digest>; CPython license text.
  pip-26.3.dist-info/licenses/LICENSE.txt — sha256:<verified digest>; pip terms.
  A second copy of the pip license matched the same digest.
Gap: No separate notice for a bundled component in the inspected split payload.
     This is an observed coverage gap, not a final licensing conclusion.
Next: Re-extract the pinned assets; enumerate notice paths with find, hash each
      with sha256sum, and compare the set against the component manifest.
```

Keep the inventory and reproduction inputs, not the extracted runtime or its
archive. If file access is denied, record the scope limitation; the blackboard
cannot import files or bypass access restrictions.
