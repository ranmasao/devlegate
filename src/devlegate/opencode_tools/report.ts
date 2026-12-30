// Copyright (c) 2026 Daniil Romanov
// Licensed under the EUPL-1.2.
// SPDX-License-Identifier: EUPL-1.2
import { tool } from "@opencode-ai/plugin"

export default tool({
  description: "Report the worker's semantic claim to Devlegate. " +
    "summary must be a concise human-readable description of implemented " +
    "changes, normally one to three short sentences; do not include test " +
    "counts, validation status, remaining work, questions, execution IDs, " +
    "or provenance. Put concrete unfinished work in remaining and required " +
    "external questions or decisions in questions. Call exactly once; before " +
    "submitting, ensure the structured claim is complete enough for independent " +
    "review. report carries required substantive deliverables not otherwise " +
    "published through the authorized protocol: research findings, reproducible " +
    "evidence, commands and actual validation results, limitations and unknowns. " +
    "A conversational final response, unpublished transcript or promised later " +
    "report is not a substitute. A simple claim needing no additional detail may " +
    "omit report; do not repeat product files, invent evidence or disclose secrets.",
  args: {
    outcome: tool.schema.enum(["completed", "incomplete", "blocked"]),
    summary: tool.schema.string(),
    remaining: tool.schema.array(tool.schema.string()),
    questions: tool.schema.array(tool.schema.string()),
    report: tool.schema.string().nullable().optional().describe(
      "Required durable deliverable and evidence for independent review."
    ),
  },
  async execute(args) {
    // Advisory feedback only: the Python event parser remains authoritative.
    const fields = ["outcome", "summary", "remaining", "questions", "report"]
    let error
    if (args === null || typeof args !== "object" || Array.isArray(args) ||
        Object.keys(args).some(key => !fields.includes(key)) ||
        fields.slice(0, 4).some(key => !Object.hasOwn(args, key))) {
      error = "arguments must have exact fields: outcome, summary, remaining, " +
        "questions, and optional report"
    } else if (!["completed", "incomplete", "blocked"].includes(args.outcome)) {
      error = "outcome must be completed, incomplete, or blocked"
    } else if (typeof args.summary !== "string") {
      error = "summary must be a string"
    } else {
      for (const field of ["remaining", "questions"]) {
        if (!Array.isArray(args[field]) ||
            !args[field].every(item => typeof item === "string")) {
          error = field + " must be list[string] (a JSON array of strings; use [] " +
            "when empty, not a string or null)"
          break
        }
      }
      if (!error && args.report !== undefined && args.report !== null &&
          typeof args.report !== "string") {
        error = "report must be a string or null, or omitted"
      }
    }
    if (error) {
      return "devlegate_report local validation failed: " + error +
        ". This response does not establish authoritative Devlegate acceptance " +
        "or permission to resubmit."
    }
    return "devlegate_report submitted; local argument validation passed. " +
      "Authoritative Devlegate acceptance is determined from the worker event " +
      "stream after the worker finishes, not by this tool response."
  },
})
