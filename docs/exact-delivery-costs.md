# Exact delivery: bounded local cost comparison

These are actual single-run observations on real local bare Git remotes, not
estimates or performance acceptance thresholds. The interval starts after the
worker's report and ACCEPT have been published and ends after the owner iteration
(including immediate optional cleanup), or after HOLD. Interrupted cases include
the first interrupted iteration, a new owner constructor and replay. No worker
execution, setup, polling delay or hosted CI is timed.

## Source attribution and reproduction

The BASE source was reconstructed in an isolated temporary source directory from
an archive of admitted HEAD, reversing the **complete** Change Explorer
`diff(BASE, HEAD)` for the only three changed production files. Their byte counts
matched `changes(BASE, HEAD)`: `runtime.py` 625534,
`runtime_state_validation.py` 36504, `cleanup_dependency.py` 2525. Other production
files were unchanged between BASE and HEAD. The existing pinned NanoYAML source
was shared read-only. This used admitted endpoints, not inferred Git parents.

Reconstructed BASE SHA-256:

- `runtime.py`: `a0fc7c4d7a2faf166dbc9ea9f0380400b568a6f50e56ea274f6c1ba6d38a5b27`
- `runtime_state_validation.py`: `150cf855032654c9380cc896ef8646b943fa47c2a9152a5528622c109570c415`
- `cleanup_dependency.py`: `2bc03073ffd007599eb1bf0f7765b99002f24509dbfd2f6148625185e3cccbce`

Hardened replacement `runtime.py` SHA-256 at measurement:
`4d4e25c02da0298a2b81907fc1420c99c64a4118608375ad202c722a49962bd8`
(620571 bytes). `runtime_store.py`:
`3746ae65ac5c0ddff463e8777b0fbd984a121d605dd27427f1bca392a27d18a9`
(98387 bytes).

Commands actually run were `python3 tools/.g3_cost.py tools/.g3-baseline` and
`python3 tools/.g3_cost.py .`. Both completed all seven scenarios. Temporary
source/archive/probe files were removed. To reproduce, save the fenced recipe
below as a temporary Python file and run it once with each source checkout as
its argument. It uses each checkout's existing identical accepted-execution
fixture; run with the project's development interpreter and pytest dependency.
An initial external-directory archive attempt was denied; the workspace-local
archive and complete reverse admitted diffs provided the permitted alternative.
The BASE observations below are retained from that original comparison. After
effect-boundary hardening, `python3 tools/.g3_rework_measure.py .` reran the same
seven scenarios and instrumentation against the hardened replacement; those are
the replacement values now shown below. The temporary probe was removed. Its
first external-path creation was denied, so it ran from the verified workspace
tools directory. No BASE reconstruction or BASE timing was repeated in this pass.

## Observed work

Each cell is **BASE → replacement**. Git counts owner-runner launches;
remote-class operations are `fetch`, `push` and `ls-remote` against the local bare
remote. SELECT/BEGIN counts are SQLite trace events on runtime-store connections.
Commit calls include zero-change commits; rows are `total_changes` deltas at
successful commit, including trigger effects and SQLite updates of equal values.
They are not distinct domain facts or separate logical delivery effects.

| Scenario | Git | Remote-class | SELECT | BEGIN | Commit calls | Committed row effects |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P=A, direct FF | 317 → 319 | 22 → 23 | 415 → 536 | 51 → 68 | 19 → 23 | 18 → 28 |
| H=A, P=A | 309 → 309 | 19 → 19 | 415 → 507 | 51 → 64 | 19 → 22 | 18 → 26 |
| H=A, forward P | 84 → 325 | 4 → 19 | 158 → 535 | 20 → 68 | 8 → 24 | 10 → 28 |
| H already in forward P | 330 → 327 | 21 → 19 | 443 → 535 | 55 → 68 | 21 → 24 | 20 → 28 |
| Incompatible forward P | 339 → 71 | 22 → 3 | 485 → 166 | 61 → 22 | 24 → 8 | 23 → 11 |
| Lost product result + replay | 379 → 366 | 25 → 25 | 485 → 606 | 60 → 78 | 23 → 27 | 18 → 28 |
| Lost canonical DONE result + replay | 395 → 361 | 28 → 25 | 487 → 599 | 59 → 75 | 24 → 27 | 23 → 33 |

The zero-forward and incompatible rows have deliberately different outcomes:
BASE held zero-forward but delivered an unreviewed merge for incompatible P;
replacement completes zero-forward and HOLDs incompatible P without product or
DONE publication. Those rows are not equal-work speed comparisons. Other rows
completed; successful product/DONE push counts were 1/1 for FF and both cuts,
0/1 for zero and forward-H. Each replay retained one successful effect of each
kind, not two. Binding-directory file inventories showed **0 added, 0 changed,
0 removed** in every measured interval, on both versions. This covers independent
generation/operation files only, not a census of Git objects, logs or SQLite/WAL.
Immutable report bytes and broader resource safety are checked by regressions.

## Observed time and limits

Seconds below are wall time and then residual (`wall − owner Git − timed SQLite
execute/commit`). The residual includes Python, filesystem work, connection
setup and cursor work not timed separately. It is an **upper bound**, not an
isolated measurement of pure orchestration CPU time. No worker time is included.

| Scenario | Wall BASE → replacement | Residual BASE → replacement |
| --- | ---: | ---: |
| FF | 1.726 → 2.063 | 0.265 → 0.300 |
| Zero | 1.421 → 1.807 | 0.194 → 0.342 |
| Zero-forward (different outcome) | 0.525 → 2.056 | 0.060 → 0.346 |
| Forward H | 1.882 → 2.125 | 0.295 → 0.365 |
| Incompatible (different outcome) | 1.984 → 0.528 | 0.263 → 0.089 |
| Product cut | 1.967 → 2.484 | 0.311 → 0.625 |
| Control cut | 1.908 → 2.056 | 0.250 → 0.309 |

There is **no overall speedup or SQL reduction claim**. Git counts are mixed
(direct FF now slightly exceeds BASE after the required proofs), while native
effect-boundary CAS/retained attribution
cost additional SQLite reads and writes. Exact candidate availability adds one
remote observation for FF. The JSON delivery/merge aggregate and post-review
merge/replay producer are removed; the added progress is required native scalar
intent/settlement, not a second authority. These measurements include G2 cleanup
and existing publication proof costs, which have separate replacement boundaries.
Single samples, local transport, uncaptured non-owner Git/other SQLite, unmeasured
global metadata files and the residual-time boundary limit generalization.
Relative to the first replacement measurement, hardening adds 11 Git launches to
FF/product-cut and 8 to zero/forward paths, with no extra remote-class operation:
actual fetched-target proof and modern DONE attribution are now checked at their
effect boundaries. Canonical-DONE replay avoids revalidating product publication
as a prerequisite for its historical ACK; independent cleanup proof remains.

The complete hardened `changes(BASE, WORKTREE)` inventory contains
8 changed production Python files, net **+2,787 UTF-8 bytes**, and 17 changed/added
test-support/test files, net **+29,622 bytes**. This is a byte-size delta, not a LOC
or complexity metric. `runtime.py` shrank by 4,963 bytes; native constraints and
transactions added 8,869 bytes in `runtime_store.py`. Removed mechanisms include
the descendant merge producer, its mutable merge statuses/decoder, the live
published-accepted report selector and the unreachable duplicate pending branch.
The net size is not evidence of runtime speed or proof sufficiency.

## Measurement recipe

```python
"""Temporary G3 measurement harness; removed after recording the results."""
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

import pytest

source = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(source / "src"), str(source / "tests")]
from test_exact_product_delivery import accepted_execution
from _control_support import Devlegate, DevlegateError, git, run_test_iteration
import devlegate.runtime as runtime
from devlegate.resource_binding import ResourceBinding
from devlegate.runtime_store import SQLiteRuntimeStore
from git_support import prepared_git_baselines

prepared_root = tempfile.TemporaryDirectory(prefix="g3-prepared-")
class Factory:
    def mktemp(self, _name):
        return Path(prepared_root.name)
prepared = prepared_git_baselines.__wrapped__(Factory())
next(prepared)

for name in ("runtime.py", "runtime_state_validation.py", "cleanup_dependency.py"):
    p = source / "src/devlegate" / name
    print("SOURCE", name, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())


def measure(root, mp, scenario):
    engine, repo, _state, _path, _original, report, _ = accepted_execution(
        root, mp, zero=scenario.startswith("zero"),
    )
    a, h = report["code_base_head"], report["workspace_head"]
    if scenario in {"forward", "zero-forward", "incompatible"}:
        parent = a if scenario == "incompatible" else h
        p = git(repo, "commit-tree", f"{parent}^{{tree}}", "-p", parent,
                "-m", "independent advance").stdout.strip()
        git(repo, "push", "origin", f"{p}:refs/heads/main")
    binding = ResourceBinding.for_execution(
        engine.recovery_workspace_manager("T-1"), report["execution_id"],
    )

    def files():
        return {str(p.relative_to(binding.directory)):
                hashlib.sha256(p.read_bytes()).hexdigest()
                for p in binding.directory.rglob("*") if p.is_file()}

    before = files()
    m = dict(git=0, network=0, git_s=0.0, selects=0, begins=0,
             commits=0, committed_rows=0, sql_s=0.0, product_push=0, done_push=0)
    real_git = runtime._git
    real_connect = SQLiteRuntimeStore._connect
    push = runtime.push_refs
    cut = False

    def count_git(*args, **kwargs):
        started = time.perf_counter()
        try:
            return real_git(*args, **kwargs)
        finally:
            m["git"] += 1
            m["network"] += args[1] in {"fetch", "push", "ls-remote"}
            m["git_s"] += time.perf_counter() - started

    def trace(sql):
        word = sql.lstrip().split()[0].upper()
        m["selects"] += word == "SELECT"
        m["begins"] += word == "BEGIN"

    class Connection:
        def __init__(self, value):
            self.value, self.last = value, 0
            value.set_trace_callback(trace)

        def __getattr__(self, key):
            return getattr(self.value, key)

        def execute(self, *args, **kwargs):
            started = time.perf_counter()
            try:
                return self.value.execute(*args, **kwargs)
            finally:
                m["sql_s"] += time.perf_counter() - started

        def commit(self):
            started = time.perf_counter()
            self.value.commit()
            m["sql_s"] += time.perf_counter() - started
            m["commits"] += 1
            m["committed_rows"] += self.value.total_changes - self.last
            self.last = self.value.total_changes

    def connect(self, **kwargs):
        return Connection(real_connect(self, **kwargs))

    def interrupted_push(repo, remote, refspec, **kwargs):
        nonlocal cut
        result = push(repo, remote, refspec, **kwargs)
        if result.returncode == 0:
            m["product_push"] += refspec.endswith(":refs/heads/main")
            m["done_push"] += refspec.endswith(":refs/heads/devlegate/control")
        target = "main" if scenario == "product-cut" else "devlegate/control"
        if (scenario.endswith("-cut") and not cut
                and refspec.endswith(f":refs/heads/{target}")):
            cut = True
            raise SystemExit("lost result")
        return result

    mp.setattr(runtime, "_git", count_git)
    mp.setattr(SQLiteRuntimeStore, "_connect", connect)
    mp.setattr(runtime, "push_refs", interrupted_push)
    started = time.perf_counter()
    error = None
    try:
        try:
            run_test_iteration(engine)
        except SystemExit:
            run_test_iteration(Devlegate(engine.env_file))
    except DevlegateError as exc:
        error = str(exc)
    m["wall_s"] = time.perf_counter() - started
    m["residual_s"] = m["wall_s"] - m["git_s"] - m["sql_s"]
    after = files()
    m.update(scenario=scenario, error=error,
             files_added=len(after.keys() - before.keys()),
             files_removed=len(before.keys() - after.keys()),
             files_modified=sum(after[k] != before[k]
                                for k in before.keys() & after.keys()))
    print("G3_COST " + json.dumps(m, sort_keys=True), flush=True)


for scenario in ("ff", "zero", "zero-forward", "forward", "incompatible",
                 "product-cut", "control-cut"):
    with tempfile.TemporaryDirectory(prefix="g3-cost-") as temporary:
        mp = pytest.MonkeyPatch()
        try:
            measure(Path(temporary), mp, scenario)
        finally:
            mp.undo()
prepared.close()
prepared_root.cleanup()
```
