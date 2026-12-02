import type { IncomingMessage } from 'node:http'
import { describe, expect, it } from 'vitest'
import { guardLocalReview } from '../../vite.config'

const backend = 'http://127.0.0.1:18090'
function headers(peer: string, host: string, target = backend, extra: IncomingMessage['headers'] = {}) {
  const headers: IncomingMessage['headers'] = { host, 'x-okb-review-ui': '1', ...extra }
  guardLocalReview({ socket: { remoteAddress: peer } as IncomingMessage['socket'], headers }, target)
  return headers
}

describe('本机审核代理', () => {
  it('仅本机页面到本机服务可以保留审核头', () => {
    expect(headers('127.0.0.1', '127.0.0.1:5173')['x-okb-review-ui']).toBe('1')
    expect(headers('::ffff:127.0.0.1', 'localhost:5173')['x-okb-review-ui']).toBe('1')
    expect(headers('::1', '[::1]:5173')['x-okb-review-ui']).toBe('1')
  })
  it.each([
    ['192.0.2.10', 'localhost:5173', backend, {}],
    ['127.0.0.1', 'console.example:5173', backend, {}],
    ['127.0.0.1', 'localhost:5173', 'https://okb.example', {}],
    ['127.0.0.1', 'localhost:5173', backend, { 'x-forwarded-for': '192.0.2.10' }],
  ] as const)('共享访问不转发本机审核标记（%s，%s）', (peer, host, target, extra) => {
    const result = headers(peer, host, target, { ...extra, authorization: 'example' })
    expect(result['x-okb-review-ui']).toBeUndefined()
    expect(result.authorization).toBe('example')
  })
})
