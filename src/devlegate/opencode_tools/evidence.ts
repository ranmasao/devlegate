// Copyright (c) 2026 Daniil Romanov
// Licensed under the EUPL-1.2.
// SPDX-License-Identifier: EUPL-1.2
import { tool } from "@opencode-ai/plugin"
import { createConnection } from "node:net"

export default tool({
  description: "Read a bounded byte range from an authorized evidence artifact.",
  args: {
    artifact_id: tool.schema.string(),
    offset: tool.schema.number().int().min(0),
    length: tool.schema.number().int().min(0).max(262144),
  },
  async execute(args) {
    const payload = Buffer.from(JSON.stringify({manifest_id: endpoint[1], ...args}))
    const header = Buffer.alloc(4)
    header.writeUInt32BE(payload.length)
    return await new Promise((resolve, reject) => {
      const socket = createConnection(endpoint[0])
      let received = Buffer.alloc(0)
      socket.setTimeout(30000, () => socket.destroy(new Error("read timed out")))
      socket.on("connect", () => socket.write(Buffer.concat([header, payload])))
      socket.on("data", chunk => {
        if (received.length + chunk.length > 1048580) {
          socket.destroy(new Error("evidence response too large")); return
        }
        received = Buffer.concat([received, chunk])
        if (received.length >= 4) {
          const length = received.readUInt32BE(0)
          if (length > 1048576) {
            socket.destroy(new Error("evidence frame too large")); return
          }
          if (received.length === length + 4) {
            resolve(received.subarray(4).toString("utf8")); socket.end()
          }
        }
      })
      socket.on("error", reject)
      socket.on("end", () => reject(new Error("incomplete evidence response")))
    })
  },
})
