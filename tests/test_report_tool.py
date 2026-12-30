# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Execute the materialized adapter with inert input and real JSONL egress.

The schema-only SDK stand-in deliberately does not validate: this exercises
arguments that reach execute despite a harness's advertised schema. It does not
claim to reproduce a particular OpenCode/provider's argument processing.
"""

import json
import shutil

import pytest

from devlegate.execution_workspace import ExecutionWorkspace
from devlegate.opencode_adapter import OpenCodeAdapter
from devlegate.worker_egress import WorkerClaim
from devlegate.worker_supervisor import WorkerSupervisor


@pytest.fixture
def report_worker(tmp_path):
    node = shutil.which("node")
    assert node is not None, "Node is required to exercise the report adapter"
    plugin = tmp_path / "node_modules" / "@opencode-ai" / "plugin"
    plugin.mkdir(parents=True)
    (plugin / "package.json").write_text('{"type":"module","main":"index.js"}')
    (plugin / "index.js").write_text(
        "export const tool = x => x; const chain = {optional: () => chain, "
        "nullable: () => chain, describe: () => chain}; "
        "tool.schema = {string: () => chain, enum: () => chain, array: () => chain};"
    )
    worker = tmp_path / "worker"
    worker.write_text(f"#!{node}\n" + r'''
const fs = require("node:fs")
const path = require("node:path")
;(async () => {
  const inputs = JSON.parse(fs.readFileSync(0, "utf8"))
  const source = path.join(process.env.OPENCODE_CONFIG_DIR,
    "tools/devlegate_report.ts")
  const module = path.join(__dirname, "report.mjs")
  fs.copyFileSync(source, module)
  const {default: tool} = await import(module)
  const observations = []
  for (const input of inputs) {
    const before = JSON.stringify(input)
    const output = await tool.execute(input)
    observations.push({before: JSON.parse(before), input, output})
    console.log(JSON.stringify({type: "tool_use", part: {
      type: "tool", tool: "devlegate_report",
      state: {status: "completed", input, output},
    }}))
  }
  fs.writeFileSync(path.join(__dirname, "observations.json"),
    JSON.stringify(observations))
})().catch(error => { console.error(error); process.exitCode = 1 })
''')
    worker.chmod(0o755)
    workspace = ExecutionWorkspace("T-1", "branch", tmp_path, "head", "base", False)

    def run(inputs):
        result = WorkerSupervisor(OpenCodeAdapter(str(worker), "inert/model", "")).run(
            workspace, json.dumps(inputs), execution_id="execution-1",
        )
        assert result.process_returncode == 0
        assert result.transport_ok, result.transport_error
        observations = json.loads((tmp_path / "observations.json").read_text())
        assert [row["before"] for row in observations] == inputs
        assert [row["input"] for row in observations] == inputs
        for row in observations:
            assert "devlegate_report accepted" not in row["output"]
        return result, [row["output"] for row in observations]

    return run


def claim(**updates):
    return dict(outcome="completed", summary="Implemented", remaining=[], questions=[],
                **updates)


@pytest.mark.parametrize("field", ["remaining", "questions"])
@pytest.mark.parametrize("value", ["[]", "later", None, {}, 1, [None], ["ok", 1]])
def test_malformed_lists_get_local_feedback_and_authoritative_refusal(
    report_worker, field, value,
):
    arguments = claim()
    arguments[field] = value
    result, outputs = report_worker([arguments])
    assert result.claim is None
    assert result.egress_error == f"devlegate_report {field} must be list[string]"
    assert "local validation failed" in outputs[0]
    expected = f"{field} must be list[string] (a JSON array of strings; use []"
    assert expected in outputs[0]
    assert "does not establish authoritative Devlegate acceptance" in outputs[0]
    assert "or permission to resubmit" in outputs[0]


@pytest.mark.parametrize("field", ["remaining", "questions"])
def test_missing_lists_are_not_defaulted(report_worker, field):
    arguments = claim()
    del arguments[field]
    result, outputs = report_worker([arguments])
    assert result.claim is None
    assert result.egress_error == "devlegate_report arguments must have exact fields"
    assert "local validation failed: arguments must have exact fields" in outputs[0]


@pytest.mark.parametrize("arguments, error", [
    (None, "arguments must have exact fields"),
    ([], "arguments must have exact fields"),
    ({}, "arguments must have exact fields"),
    ({**claim(), "extra": True}, "arguments must have exact fields"),
    ({**claim(), "outcome": "future"}, "outcome is invalid"),
    ({**claim(), "summary": None}, "summary must be a string"),
    (claim(report=[]), "report must be a string or null"),
])
def test_other_malformed_arguments_get_local_feedback(report_worker, arguments, error):
    result, outputs = report_worker([arguments])
    assert result.claim is None
    assert result.egress_error == f"devlegate_report {error}"
    assert "local validation failed" in outputs[0]


def test_empty_lists_and_omitted_report_are_valid(report_worker):
    result, outputs = report_worker([claim()])
    assert result.claim == WorkerClaim("completed", "Implemented", (), ())
    assert result.egress_ok
    assert "submitted; local argument validation passed" in outputs[0]


@pytest.mark.parametrize("report", [None, "Research\nEvidence: café 🙂\n"])
@pytest.mark.parametrize("outcome", ["completed", "incomplete", "blocked"])
def test_valid_claim_only_acknowledges_local_submission(report_worker, report, outcome):
    arguments = claim(report=report)
    arguments.update(outcome=outcome, remaining=["next action"], questions=["decision"])
    result, outputs = report_worker([arguments])
    assert result.egress_ok
    assert result.claim == WorkerClaim(
        outcome, "Implemented", ("next action",), ("decision",), report,
    )
    assert "submitted; local argument validation passed" in outputs[0]
    assert "after the worker finishes, not by this tool response" in outputs[0]


def test_local_submission_cannot_accept_duplicate_claims(report_worker):
    result, outputs = report_worker([claim(), claim()])
    assert result.claim is None
    assert result.egress_error == "duplicate devlegate_report event"
    assert all(
        "submitted; local argument validation passed" in text for text in outputs
    )


def test_local_feedback_does_not_enable_session_correction(report_worker):
    malformed = claim()
    malformed["remaining"] = "[]"
    result, outputs = report_worker([malformed, claim()])
    assert result.claim is None
    assert result.egress_error == "devlegate_report remaining must be list[string]"
    assert "local validation failed" in outputs[0]
    assert "submitted; local argument validation passed" in outputs[1]
