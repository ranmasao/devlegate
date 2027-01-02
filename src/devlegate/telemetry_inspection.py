# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Advisory presentation of retained local evidence, independent of report reads."""

import re
import sqlite3

from devlegate.runtime_store import RuntimeStoreError, SQLiteRuntimeStore
from devlegate.worker_telemetry import TelemetryStore


def _machine_values(value):
    """The local YAML subset supports integers; retain units in numeric field names."""
    if isinstance(value, list):
        return [_machine_values(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in {"started", "ended", "elapsed", "elapsed_seconds"}:
            name = {"started": "started_unix_ms", "ended": "ended_unix_ms"}.get(
                key, "elapsed_ms",
            )
            result[name] = int(item * 1000) if item is not None else None
        elif key == "cost":
            result["cost_decimal"] = str(item) if item is not None else None
        else:
            result[key] = _machine_values(item)
    return result


def validate_selector(scope, identity, limit=20, offset=0):
    if not isinstance(scope, str) or scope not in {"execution", "ticket", "service"}:
        raise ValueError("telemetry requires execution, ticket or service scope")
    if scope == "service":
        if identity is not None:
            raise ValueError("telemetry service takes no identity")
    elif not isinstance(identity, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,255}", identity,
    ):
        raise ValueError("telemetry requires an exact canonical object ID")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("telemetry limit must be between 1 and 50")
    if type(offset) is not int or not 0 <= offset <= 100_000:
        raise ValueError("telemetry offset must be between 0 and 100000")


def inspect_telemetry(state_dir, project, scope, identity=None, limit=20, offset=0):
    validate_selector(scope, identity, limit, offset)
    result = {
        "schema": "devlegate.inspect-telemetry.v1", "object_type": "telemetry",
        "scope": scope, "identity": identity, "project": project,
        "informational": True, "mutation_authorized": False,
        "canonical_report": "not_loaded", "samples_atomic": False,
        "coverage": {
            "basis": "retained-local-supervisor-observations",
            "complete_launch_history": False,
            "unobserved_launches": None,
            "detail_order": "newest-first",
            "child_detail_limit": 10,
            "note": "Missing rows are not proof of no launch. Elapsed is a sampled "
                    "lower bound for unfinished attempts; tool times may overlap.",
        },
    }
    try:
        result["observation"] = _machine_values(TelemetryStore(
            state_dir / "telemetry" / "workers.sqlite3",
        ).inspect(project=project, scope=scope, identity=identity,
                  limit=limit, offset=offset))
    except (sqlite3.Error, OSError, ValueError, TypeError, OverflowError) as error:
        result["observation"] = {"state": "unavailable", "reason": str(error)[:512]}
        return result

    # These are separately sampled local facts, never synthesized reports or
    # current-generation authorization. A retry stays distinct from a reopening.
    store = SQLiteRuntimeStore(state_dir, project)
    observation = result["observation"]
    executions = dict.fromkeys(row["execution"] for row in observation["attempts"])
    executions.update(dict.fromkeys(
        row["execution"] for row in observation["executions"]
    ))
    if scope == "execution":
        executions[identity] = None
    try:
        context = store.observe_telemetry_context(
            executions, scope=scope, identity=identity,
        )
    except (RuntimeStoreError, OSError, ValueError, TypeError) as error:
        context = {"state": "unavailable", "reason": str(error)[:512]}
    result["local_execution_evidence"] = context
    # Apply the same publication bound to standalone reads as to hosted IPC.
    from devlegate.ipc_protocol import MAX_PAYLOAD_BYTES, encode_success_response

    if len(encode_success_response("telemetry", result)) > MAX_PAYLOAD_BYTES:
        result.pop("local_execution_evidence", None)
        result["observation"] = {
            "state": "unavailable",
            "reason": "Telemetry exceeds the local IPC limit; reduce --limit.",
        }
    return result
