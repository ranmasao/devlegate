// Copyright (c) 2026 Daniil Romanov
// Licensed under the EUPL-1.2.
// SPDX-License-Identifier: EUPL-1.2
import { tool } from "@opencode-ai/plugin"
export default tool({
  description: "List only paths and metadata of changed files; never code or " +
    "patch text. Prefer this before individual diffs and page only " +
    "as far as needed. Submodule status is structural; .gitmodules " +
    "is separate and parent checkpoints do not save nested edits. " +
    "WORKTREE pages are live observations; re-query after edits.",
  args: {from: tool.schema.string(), to: tool.schema.string(),
    cursor: tool.schema.string().optional()},
  async execute(args) {
    return await request({operation: "changes", token: endpoint[1],
      from: args.from, to: args.to,
      ...(args.cursor === undefined ? {} : {cursor: args.cursor})})
  },
})
