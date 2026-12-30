// Copyright (c) 2026 Daniil Romanov
// Licensed under the EUPL-1.2.
// SPDX-License-Identifier: EUPL-1.2
import { createConnection } from "node:net"
async function request(args) {
  const payload = Buffer.from(JSON.stringify(args))
  const header = Buffer.alloc(4); header.writeUInt32BE(payload.length)
  return await new Promise((resolve, reject) => {
    const socket = createConnection(endpoint[0])
    let received = Buffer.alloc(0)
    socket.setTimeout(30000, () => socket.destroy(new Error("request timed out")))
    socket.on("connect", () => socket.write(Buffer.concat([header, payload])))
    socket.on("data", chunk => {
      received = Buffer.concat([received, chunk])
      if (received.length > 8196) {
        socket.destroy(new Error("response too large")); return
      }
      if (received.length >= 4 && received.length === received.readUInt32BE(0) + 4) {
        socket.end(); resolve(received.subarray(4).toString("utf8"))
      }
    })
    socket.on("error", () => reject(new Error("Change Explorer unavailable")))
    socket.on("end", () => {
      if (received.length < 4 || received.length !== received.readUInt32BE(0) + 4)
        reject(new Error("incomplete response"))
    })
  })
}
