// Copyright (c) 2026 Daniil Romanov
// Licensed under the EUPL-1.2.
// SPDX-License-Identifier: EUPL-1.2
import { tool } from "@opencode-ai/plugin"
export default tool({
  description: "Return a bounded text diff of one explicit file identified " +
    "with changes first. Request more pages only as needed; " +
    "has_more means the diff is incomplete. Binary, oversized or " +
    "expensive diffs can be unavailable, not unchanged. Submodule " +
    "nested diffs are unavailable; .gitmodules is separate and " +
    "parent checkpoints do not save nested edits. " +
    "WORKTREE pages are live observations; re-query after edits.",
  args: {from: tool.schema.string(), to: tool.schema.string(),
    path: tool.schema.string(), cursor: tool.schema.string().optional()},
  async execute(args) {
    return await request({operation: "diff", token: endpoint[1],
      from: args.from, to: args.to, path: args.path,
      ...(args.cursor === undefined ? {} : {cursor: args.cursor})})
  },
})
