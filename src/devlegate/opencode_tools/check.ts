// Copyright (c) 2026 Daniil Romanov
// Licensed under the EUPL-1.2.
// SPDX-License-Identifier: EUPL-1.2
import { tool } from "@opencode-ai/plugin"
export default tool({
  description: "On demand, use the equivalent of git diff --check for introduced " +
    "whitespace errors and conflict markers. Use HEAD to WORKTREE for " +
    "this attempt or BASE to WORKTREE for cumulative changes. Findings " +
    "are advice, not a failure or an automatic fix; partial or " +
    "unavailable results are not clean. " +
    "WORKTREE pages are live observations; re-query after edits.",
  args: {from: tool.schema.string(), to: tool.schema.string(),
    cursor: tool.schema.string().optional()},
  async execute(args) {
    return await request({operation: "check", token: endpoint[1],
      from: args.from, to: args.to,
      ...(args.cursor === undefined ? {} : {cursor: args.cursor})})
  },
})
