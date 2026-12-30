// Copyright (c) 2026 Daniil Romanov
// Licensed under the EUPL-1.2.
// SPDX-License-Identifier: EUPL-1.2
import { tool } from "@opencode-ai/plugin"
export default tool({
  description: "List available virtual task checkpoints and endpoints. " +
    "These are task states, not raw Git commits; use the inventory to " +
    "select only useful comparisons.",
  args: {},
  async execute() {
    return await request({operation: "revisions", token: endpoint[1]})
  },
})
