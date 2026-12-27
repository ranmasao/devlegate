# Optional source navigation experiment

This is development tooling, independent of runtime architecture, schema 21,
and the TASK-257 zero-error type baseline. It adds no installed runtime command,
dependency, index authority, daemon or MCP service. Historical audit counts are
motivation, not this experiment's input or a current semantic graph.

## Use at the existing command seam

From the intended checkout, with Python 3.12+:

```sh
python3 tools/source_query.py project_tree --root . --limit 20
python3 tools/source_query.py outline --root . --path src/devlegate/runtime.py --limit 10
python3 tools/source_query.py find_symbol --root . --path src/devlegate/runtime.py \
  --name ServiceEngine._prepare_execution_workspace
python3 tools/source_query.py source --root . --path src/devlegate/runtime.py \
  --span 6379 4 6399 0
python3 tools/source_query.py references --root . --path src/devlegate/runtime.py \
  --name _prepare_execution_workspace --limit 5
python3 tools/source_query.py callers --root . --path src/devlegate/runtime.py \
  --name self._prepare_execution_workspace --limit 5
```

Line numbers above illustrate the measured source, not a permanent source pin.
First find the symbol again and use the returned span/hash. The inspected module
was 654,095 bytes (SHA-256
`efcd194513878dd4a90c4118c9ee44bb11979adebf236bc38ad98bd8ca34ea10`).
It had 392 class/function definitions. The selected method occupied zero-based
`[6379,4]..[6501,24]`; bounded source inspection returned its first twenty lines.
One lexical reference/call was found at `[5140,24]`, owned lexically by
`ServiceEngine._run_iteration_body`. This is a navigation observation, not proof
that no other module, alias, callback or dynamically selected consumer exists.

### Scoped optional engineering instruction

For worker or Reviewer navigation in an explicitly selected source checkout:
try a bounded outline or symbol search before reading a large module. Request
only the needed source span, compare generations between pages, and treat
lexical references as leads. Follow aliases/configuration with ordinary
read/grep/glob. If this CLI refuses, is absent, or does not support a language,
continue with those existing tools. Never paste a whole-tree AST/graph by
default. This instruction is optional and project-local; no agent permission,
global OpenCode configuration, or Reviewer capability is changed.

## Boundary and semantics

`devlegate.source-query.v1` is JSON with deterministic ordering. There is no
shared AST taxonomy. `python_records` and `json_records` produce the same small
record envelope; language-specific kinds/qualified names remain distinct.

* Records carry `language`, canonical root-relative POSIX `path`, `local`,
  `qualified`, `kind`, span where applicable, optional signature/metadata,
  raw-content SHA-256, and backend name/version. Signatures are currently null;
  retrieve exact source instead of relying on a reconstructed display signature.
  Symbols additionally carry syntactic confidence and definition provenance;
  edges carry confidence/provenance and an `edge` discriminator. File/diagnostic
  records use nullable symbol fields. Path/hash/span disambiguate duplicate
  local or qualified names; these are not universal canonical symbol IDs.
* Coordinates are zero-based **Unicode code points**, half-open, on decoded
  original text. Python encoding cookies are honored. UTF-8 byte columns from
  `ast` are converted using the decoded line re-encoded as UTF-8. LF, CRLF and
  CR are physical newlines; Unicode separators inside literals are not. Exact
  source retains original whitespace/newlines and includes only the reported
  span (Python definition spans start at `def`/`class`, excluding decorators).
  A future LSP adapter must negotiate `positionEncoding`; UTF-16 default columns
  must be converted against that document version, including surrogate pairs.
* `outline`/`find_symbol` expose Python function/class definitions, including
  nested definitions, and JSON documents/top-level properties. JSON qualified
  names are escaped JSON Pointers, e.g. `/entry~1point`, not dotted Python names.
  JSON is the deliberately small second **data language**, not an implementation
  of JavaScript or another compiled language. Arrays/nested properties are
  available through source, not a recursive symbol hierarchy.
* `find_symbol` is case-sensitive qualified-name substring search. `source`
  requires a path and exact qualified name or explicit span; oversized symbols
  require a smaller span. `references` matches Python `Name`/`Attribute` load
  spellings. `callers` matches the entire syntactic callable expression (e.g.
  `self.method`); `callees` matches lexical owning qualified name. These are
  **lexical call sites**, not resolved targets. Decorators/defaults/bases belong
  to the outer lexical owner; lambdas/comprehensions have no independent symbol
  identity in this prototype. `dependencies` returns import syntax with null
  resolved target, not a module graph.
* `diagnostics` checks parse syntax, not typing. A Python `SyntaxError` returns
  its precise location, `invalid`, and `partial_cst: unavailable`; other healthy
  files remain queryable. Explicit source spans work even in broken files.
  No last-good parse is represented as current. Installed Tree-sitter is absent,
  so there is no partial CST fallback to pretend exists.
* Capabilities are explicit per language on every response. JSON references,
  calls and dependencies; all resolved references; and `changed_symbols` are
  unsupported. Unknown resolution is never an empty proven graph. All Python
  reference/call/dependency responses are `partial`, including zero matches.
  Unsupported file/capability pairs are counted and sampled separately.
  No cross-language link is inferred from matching names or JSON string values.
  A future link requires an attributed interface/import/build declaration and
  language-specific resolver evidence.
* `complete` means the admitted **syntactic query scope** was processed, not
  global semantic completeness. Pages contain `total_items`, `next_offset` and
  `generation`; follow offsets only while the generation is unchanged. Otherwise
  discard accumulated pages and restart. Diagnostics/issues/unsupported pairs
  are bounded samples with full counts. `partial`, `changed-during-query` and
  a JSON `refused` response (exit 2) must not be interpreted as zero results.

## Scope, freshness and safety

The caller selects one explicit root (`--root .` for the admitted WORKTREE).
There is no discovery of other checkouts or roots from Git, imports or config.
Use separate root invocations for multi-root projects; there is no combined
module/type resolver or cross-root semantic completeness claim. Relative paths
cannot contain absolute prefixes, empty/dot/parent segments or excluded names.
Unrecognized extensions are outside the admitted source scope, not analyzed as
Python. `project_tree` lists admitted source files, not every filesystem entry.

The scanner admits `.py` and `.json`, plus hashes `pyproject.toml`,
`pyrightconfig.json`, `tsconfig.json` and `setup.cfg` wherever encountered.
It excludes hidden paths, vendor/cache/build/environment directories and names
containing secret/credential/token/password. This conservative policy can omit
legitimate source with such names; use read/grep for it. It is not secret
classification: choose a source-only root, never a credentials directory.
Generated source in ordinary directories is included; generated/vendor trees
under excluded names are omitted. No project configuration is executed, no
module imported, and no inferred environment/import path followed. Supporting
project-specific generated scopes would require an explicit bounded policy.

Every query reads actual bytes, including dirty and new untracked source.
Generation hashes bind file membership/path/content, admitted config contents,
scope policy/schema, explicit root, interpreter executable and Python version.
The syntax-only backend has no environment-dependent import resolver. It neither
consults HEAD nor uses mtime as freshness authority. Add/delete/rename and
same-size/same-mtime edits invalidate generation. There is no persistent cache.

Descriptor-relative `O_NOFOLLOW` reads refuse file/directory symlinks, including
replacement races below the selected root. There is no following of config
`extends`, workspace folders or import targets. File kinds and read metadata are
checked; contents/membership/config are resampled after analysis. Changed samples
are explicitly labeled. This is **not an atomic filesystem snapshot** and cannot
detect changes restored between samples. Consumers must requery before using an
old span after edits; source inspection has no mutation authority.

Limits: 1 MB/file, 32 MB total admitted content, 4,000 files, 30,000 directory
entries, depth 32, cooperative scan/query/per-file analysis deadlines, 50,000
records per file/result, page size 1–100, offset at most 100,000, name at most
200 characters, source spans at most 16,384 characters, output at most 65,536
JSON bytes. Narrow the root/path on refusal. Python/JSON parser recursion errors
become known diagnostics, not stale data. The CLI launches no subprocesses,
network requests, shell, provider or index writer. All effects in tests are
disposable source files. Limits are local navigation safeguards, not an OS
sandbox for hostile parser exploits.

## Backend comparison and actual installed capabilities

Observed on Linux, `/usr/bin/python3` **3.14.10**, OpenCode **1.19.6**,
Pyright **1.1.412**, Node **26.15.1**, ripgrep **16.0.0**, pytest **9.2.0**,
Ruff **0.17.8**. Those are experiment pins, not new runtime requirements.
Tree-sitter, its Python grammar and python-lsp-server are **not installed**;
no timing or version pin for those unexecuted alternatives is claimed.

| Approach | Useful boundary | Costs/limits and decision |
| --- | --- | --- |
| stdlib `ast` | Exact Python definitions/spans, lexical call/import evidence; no dependencies | Minimal viable backend now. Broken syntax loses that file's structure, with exact diagnostic and source fallback. No type/module resolution. |
| stdlib `symtable` | Python locals/globals/free/nonlocal/import binding classification | Measured separately. It supplies neither exact reference spans nor inter-module/type/call resolution; adding a second parallel symbol authority would not solve dynamic edges. Not used by the query CLI. |
| Tree-sitter | Grammar-specific, error-tolerant CST; byte spans and edited-tree parsing | Would improve broken-code outlines and support another programming language. Requires pinned parser binding **and grammar/ABI**, per-grammar extraction and byte/coordinate adapters. Does not provide a module/type resolver. Not installed or benchmarked here; no incremental cache implemented. |
| Pyright over LSP | Negotiated document/workspace symbols, definitions, references, call hierarchy | Installed protocol probe succeeds. Requires interpreter/typeshed/import/config binding, document synchronization, bounded warmup/cancellation and version attribution before integrating semantic results. No private APIs used. |
| Python LSP Server | Standard LSP, Jedi-backed symbols/definitions/references; plugin diagnostics | Not installed. Must pin server, Jedi and enabled plugins/config sources, disable unneeded effects and constrain roots. More dependency/configuration variability; no evidence here to prefer it over installed Pyright. |

`opencode --version`, `opencode --help`, `opencode debug --help` and
`opencode debug lsp --help` establish actual CLI support for diagnostics,
workspace-symbol search and document symbols. This worker's injected tool list
contains no native LSP operation. CLI support does not establish that a given
agent/session has the native tool enabled or an analyzer ready. No resolved user
configuration, credential store or external project was read, and no OpenCode
model session or analyzer auto-download was launched for the experiment.

`measure_source_query.py --lsp` starts only the installed
`pyright-langserver --stdio` in a disposable, inert one-file project, with a
sanitized environment and no inherited user/provider configuration. It exchanges
LSP initialize/initialized, negotiates advertised capabilities, opens version 1,
requests symbols/references, sends a broken version 2, requests symbols again,
then shutdown/exit (bounded termination fallback). It never points the analyzer
at the product checkout. Missing analyzer returns `unavailable`; unsupported
capabilities and timeouts are reported, leaving source/read/grep usable.

Observed Pyright capabilities: document symbols, references, definitions,
workspace symbols, call hierarchy; incremental document sync (`2`); default
UTF-16 positions; no pull `diagnosticProvider`. Initialize took 181.013 ms,
first symbols 224.170 ms (3 results), references 6.030 ms (one consumer), and
symbols after broken edit 3.349 ms (one partial symbol). No publishDiagnostics
notification was observed before shutdown. A response to a request does not
carry a document-version/completeness receipt; absence of diagnostics is not
clean analysis. The probe explicitly reports unknown semantic freshness rather
than calling a warmed or stale server globally current. No semantic result from
this probe is served by the source-query CLI.

## Reproducible offline measurements

```sh
python3 tools/measure_source_query.py --root . --lsp
./dev test -q tests/test_source_query.py
./dev lint
```

The measurement emits aggregate counts, timing, hashes and bounded query sizes,
not raw ASTs/graphs. Root is the explicitly supplied current worktree. The
following single-host sample included dirty/new tooling files. Timing varies;
"cold" means first parse in this process, **not cold filesystem caches**. There
is no incremental index/cache. Warm is a repeated fresh parse. Counts can change
as the prototype itself changes; the large-module content hash above pins the
representative module independently.

| Observation | Result |
| --- | --- |
| Source/config scan | 239 files, 5,521,198 bytes, 28.469 ms, no issues |
| Full Python parse + node count, first/repeat | 237 files, 832,724 nodes, zero failures; 1,736.950 / 1,682.276 ms |
| `symtable` full Python pass | 12,571 scopes, 80,690 identifiers, zero failures; 675.806 ms |
| Runtime module outline first/repeat | 427.668 / 488.161 ms; 10 of 392 symbols; 5,277 response bytes/page |
| In-memory text definition search | 3.073 ms; 392 lines; 28,760 JSON bytes |
| Actual `rg` subprocess definition search | 5.148 ms; exit 0; 21,697 stdout bytes |
| Whole runtime module text | 654,095 bytes |

The text search uses `^\s*(async def |def |class )` and includes all definition
lines; outline is a ten-item page and includes full metadata plus two whole-scope
content samples. These are intentionally different costs/output affordances,
not a claim that structural search is faster. Full fresh parsing was measured
before considering a cache; it is cheap enough for this optional prototype,
but query overhead is substantial compared with grep. No cache is justified by
this sample alone. The real rg subprocess receives the securely sampled module
bytes on stdin, avoiding a second unsafe path open after snapshot acquisition.

The paired fixture asks both routes the identical task: locate `target`'s
definition, exact source and direct consumers. It includes a real direct call,
an import alias consumer, comments/strings and a JSON spelling decoy.

| Offline route | Calls | Returned bytes | Time | Discovery |
| --- | --- | ---: | ---: | --- |
| Text | glob 1, grep 1, read 1, structural 0 | 597 | 0.063 ms | 7 candidate lines; direct consumer recoverable, alias needs follow-up |
| Structural | glob 0, grep 0, read 0, structural 3 | 4,648 | 2.488 ms | Direct consumer `use`; excludes text/JSON decoys; misses aliased `indirect`, reports partial |

Text operations in this paired table are deterministic in-process equivalents,
not actual agent tool RPC latency. The current-checkout rg row above is a real
subprocess. Accuracy here is fixture-grounded, not an agent quality evaluation.
There were **no model sessions**: provider/model/variant, input/output/reasoning
tokens, cache reads/writes and billed quota are **not applicable/unmeasured**,
not zero-cost provider telemetry. A real paired agent experiment requires
separate authorization; no paid sessions were launched.

## Integration disposition and remaining costs

**Go** for opt-in local CLI navigation, especially bounded outline/source on
large modules. **No-go** for mandatory self-hosted deployment, native semantic
consumer completeness claims, or adding MCP/another daemon now. The fixture
actually increases response bytes and latency; there is no measured agent-token
or accuracy benefit to justify rollout. Preserve read/grep and the current
worker/Reviewer seam.

Another programming language needs its grammar and symbol extraction, project
roots/generated/vendor policy, module/type resolver or supported existing LSP,
coordinate conversion, source generation/config/interpreter attribution,
capability/error/warmup handling and effect-isolated safety fixtures. JSON proves
the record boundary is not dotted-name/function-shaped; it does not pay those
language integration costs. No impact analysis, vector store or RAG is proposed.

Coordination handoff: TASK-214 can consume operation/count/bytes/elapsed fields
from the offline report; any future authorized paired sessions must record
provider/model/variant and input/output/reasoning/cache categories separately.
No TASK-214 telemetry schema was supplied in this checkout, so no adapter or
invented production event contract was added. TASK-257 should keep its own pinned
interpreter, Pyright version/config/import roots and reproducible type-baseline
command; this syntax corpus and disposable LSP probe do not claim its zero-error
goal or alter diagnostics policy. A semantic adapter must bind those exact
inputs before comparing type results. The cited control-only audit program was
not accessible in the admitted source tree and was not fetched from control.

References (research, not installed capability evidence):

* [Pyright 1.1.412 README](https://github.com/microsoft/pyright/blob/1.1.412/README.md)
* [Python LSP Server README](https://github.com/python-lsp/python-lsp-server/blob/develop/README.md)
* [Tree-sitter basic parsing and byte coordinates](https://tree-sitter.github.io/tree-sitter/using-parsers/2-basic-parsing.html)
* [LSP 3.17 capabilities, synchronization and position encodings](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/)
