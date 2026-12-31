# OpenCode adapter boundary

The existing `OPENCODE_BIN`, `OPENCODE_MODEL` and `OPENCODE_AGENT` settings select
the `OpenCodeAdapter` passed by `ServiceEngine` to its single `WorkerSupervisor`.
Implementation and evidence launches, under direct, internal and systemd hosting,
all use that supervisor's `run` path. A queued ticket reset replaces the adapter
from its already-admitted fresh settings before launching the new execution.

`opencode_adapter.py` owns command construction, OpenCode permission/environment
configuration, tool materialization and JSONL interpretation. Its preparation context retains the
configuration through supervision and cleans dedicated temporary configurations
on setup failure and exit. A `PreparedBlackboard` configuration is staged before
the effective prompt and remains owned and cleaned by the outer execution
resource scope. Preparation does not spawn, signal or allocate containment.

The reporting, Change Explorer, Blackboard and evidence clients are packaged
UTF-8 resources in `src/devlegate/opencode_tools/`. Materialization copies static
reporting bytes and binds owner-provided endpoint values using JSON literals.
The diagnostics plugin remains its existing packaged `diagnostics_plugin.mjs`
resource. The wheel package-data declaration includes the tools; source archives
carry them and standalone/Arch/Debian artifacts carry the same wheel payload.
There is no Node/npm installation step or new runtime dependency.

The supervisor retains spawn/identity, pipe drain, prompt delivery, signals,
containment and retirement, plus result delivery. `OpenCodeDecoder` is the single
production OpenCode event decoder. The supervisor supplies bounded frames and
renders its typed inert display projection. The adapter forwards parsed semantic
candidates to `WorkerEgressParser` independently of envelope validation. The
latter retains strict claim schema validation and the
exactly-one-report rule. Report tool responses acknowledge
local argument validation only; the existing authoritative event parser still
refuses malformed and duplicate claims. Channel authentication, peer checks,
access scopes and owner polling remain with the existing channels/supervisor.

## Observations and authority

`OpenCodeRunResult.observation` and `WorkerRunResult.observation` carry immutable
typed observations to the existing owner. They retain one exact bounded session
ID, the latest event identity (kind, part/message/call IDs and timestamp when
present), and the latest top-level CLI error. Missing fields are `None`, never
reconstructed from model output, nested tool results, exports or shared logs.
Conflicting session IDs, malformed and unsupported events fail transport.

An error retains a bounded name, integer HTTP status, retryability, numeric
retry-after hints and the response error type/window/reset values when present
in a JSON response body of at most 64 KiB. It does not retain messages, headers,
URLs or raw response bodies that could contain credentials. Later supported
events mark the previous error nonterminal. A final attributed known named error
is terminal only after a positive normal process exit with intact transport and no
interruption; otherwise terminality remains unknown. Exit and semantic egress
remain independent facts. These observations confer no retry, scheduling,
resumption or persistence authority.

See [the supported CLI evidence](opencode-event-evidence.md) for the actual live
contract, metadata consumers, fixture diagnosis and reproduction commands.

## Package proof

`tools/probe_opencode_preparation.py` runs with a selected installed Python or
standalone PEX interpreter. It checks deterministic tool materialization,
dedicated/borrowed config ownership, permission configuration and evidence-mode
environment hygiene without inference or production resources. Python install
and standalone distribution proofs invoke it. Wheel regressions execute it
through both extracted and zip-imported packages. The native package smoke
fixture also exercises installed preparation using the embedded interpreter.
The installed-artifact regressions run the real wheel/sdist proof with hostile
ambient Python settings, reject a wheel missing the reporting resource, and
execute preparation from a built eager standalone's installed wheel payload.
