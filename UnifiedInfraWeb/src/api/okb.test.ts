import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LOCAL_REVIEW_SESSION, okbApi, type GovernanceAuth } from './okb'

const token = 'mock-review-credential'
const proposal = { base_revision_id: 'v1', conditions: [], time_constraints: '', reason: '修订条件' }
const batch = { batch_id: 'batch-1', items: [{ edge_id: 'edge', revision_id: 'v1' }] }
const requests = [
  { path: '/review/edges/pending', method: 'GET', body: undefined, run: (t: GovernanceAuth) => okbApi.pendingEdges(t) },
  { path: '/review/edges/approve-batch', method: 'POST', body: batch, run: (t: GovernanceAuth) => okbApi.approveBatch(batch, t) },
  { path: '/edges/e%2F1/governance', method: 'GET', body: undefined, run: (t: GovernanceAuth) => okbApi.edgeGovernance('e/1', t) },
  { path: '/edges/e%2F1/proposals', method: 'POST', body: proposal, run: (t: GovernanceAuth) => okbApi.createEdgeProposal('e/1', proposal, t) },
  { path: '/edges/e%2F1/proposals/p%3F1/approve', method: 'POST', body: undefined, run: (t: GovernanceAuth) => okbApi.decideEdgeProposal('e/1', 'p?1', { decision: 'approve', reason: '不应发送' }, t) },
  { path: '/edges/e%2F1/proposals/p%3F1/reject', method: 'POST', body: { reason: '证据不足' }, run: (t: GovernanceAuth) => okbApi.decideEdgeProposal('e/1', 'p?1', { decision: 'reject', reason: '证据不足' }, t) },
]

describe('治理 API', () => {
  const fetchMock = vi.fn<typeof fetch>()
  beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal('fetch', fetchMock) })
  afterEach(() => vi.unstubAllGlobals())

  it.each([
    [200, 'local', true], [200, '', false], [200, 'expert', false], [204, 'local', false],
  ] as const)('探测 status=%d、标记=%s，返回 %s', async (status, marker, expected) => {
    const response = new Response(null, { status, headers: marker ? { 'X-OKB-Review-Session': marker } : {} })
    fetchMock.mockResolvedValueOnce(response)
    expect(await okbApi.probePendingEdges()).toBe(expected)
    expect(fetchMock.mock.calls.length).toBe(1)
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/api/v1/review/edges/pending')
    expect(init?.method ?? 'GET').toBe('GET')
    expect(init?.credentials).toBe('same-origin')
    expect(new Headers(init?.headers).get('X-OKB-Review-UI')).toBe('1')
    expect(new Headers(init?.headers).has('Authorization')).toBe(false)
    expect(init?.body).toBeUndefined()
  })

  it.each([401, 403, 404, 503])('匿名探测保留 HTTP %d，不重试或改发 POST', async status => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status }))
    await expect(okbApi.probePendingEdges()).rejects.toMatchObject({ name: 'OkbApiError', status })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0]![1]?.method ?? 'GET').toBe('GET')
  })

  it.each(requests)('$method $path 只在 Authorization 发送凭据，禁止重定向', async ({ path, method, body, run }) => {
    const result = { marker: 'mock response' }
    fetchMock.mockResolvedValueOnce(Response.json(result))
    expect(await run(token)).toEqual(result)
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe(`/api/v1${path}`)
    expect(init?.method ?? 'GET').toBe(method)
    expect(init?.body).toBe(JSON.stringify(body))
    const headers = new Headers(init?.headers)
    expect(headers.get('Authorization') === `Bearer ${token}`).toBe(true)
    expect(headers.has('X-OKB-Review-UI')).toBe(false)
    expect(init?.credentials).toBe('omit')
    expect(init?.redirect).toBe('error')
  })

  it.each(requests)('$method $path 本地模式只用同源 cookie 和 UI 请求头', async ({ run }) => {
    fetchMock.mockResolvedValueOnce(Response.json({}))
    await run(LOCAL_REVIEW_SESSION)
    const init = fetchMock.mock.calls[0]![1]
    expect(init?.credentials).toBe('same-origin')
    expect(init?.mode).toBe('same-origin')
    expect(init?.redirect).toBe('error')
    const headers = new Headers(init?.headers)
    expect(headers.has('Authorization')).toBe(false)
    expect(headers.get('X-OKB-Review-UI')).toBe('1')
  })

  it.each(requests)('$method $path 缺少凭据时不发请求', async ({ run }) => {
    await expect(run('   ')).rejects.toMatchObject({ status: 401 })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it.each([401, 403, 409, 503])('保留 HTTP %d，不解析或回显错误正文', async status => {
    const response = Response.json({ error: `Bearer ${token}` }, { status, statusText: token })
    const json = vi.spyOn(response, 'json')
    fetchMock.mockResolvedValueOnce(response)
    await expect(okbApi.pendingEdges(token)).rejects.toMatchObject({ status, message: expect.not.stringContaining(token) })
    expect(json).not.toHaveBeenCalled()
  })

  it('网络错误与 JSON 解析错误均不回显底层信息', async () => {
    fetchMock.mockRejectedValueOnce(new Error(token)).mockResolvedValueOnce(new Response(token))
    for (let n = 0; n < 2; n++) {
      await expect(okbApi.pendingEdges(token)).rejects.toMatchObject({ name: 'OkbApiError', message: expect.not.stringContaining(token) })
    }
  })

  it('治理请求不会将凭据带到后续公共请求', async () => {
    fetchMock.mockImplementation(async () => Response.json({}))
    await okbApi.pendingEdges(token)
    await okbApi.graph()
    expect(new Headers(fetchMock.mock.calls[1]![1]?.headers).has('Authorization')).toBe(false)
  })
})
