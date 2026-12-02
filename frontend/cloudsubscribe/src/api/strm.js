/** STRM 维护端点：按网盘目录预检、重建与监听端口探测。 */

import { buildQuery } from "./client"

export function createStrmApi(client) {
  return {
    /** 预演：只统计不写盘，用于执行前确认影响范围。 */
    scan(payload) {
      return client.post("strm/scan", payload)
    },
    /** 执行：按目录实际生成或重写 STRM。 */
    rebuild(payload) {
      return client.post("strm/rebuild", payload)
    },
    /** 探测本地监听与对外可访问性。 */
    portCheck(port = 0) {
      return client.get(`strm/port_check${buildQuery({ port: port || undefined })}`)
    },
  }
}
