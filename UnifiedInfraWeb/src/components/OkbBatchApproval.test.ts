import { createSSRApp, defineComponent, onServerPrefetch, reactive, type Ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { beforeEach, expect, it, vi } from 'vitest'
import { LOCAL_REVIEW_SESSION } from '../api/okb'
import OkbBatchApproval from './OkbBatchApproval.vue'

const api = vi.hoisted(() => ({ pendingEdges: vi.fn(), approveBatch: vi.fn() }))
vi.mock('../api/okb', () => ({ okbApi: api, LOCAL_REVIEW_SESSION: Symbol('local-review-session') }))
const credential = 'synthetic-batch-token'
const edge = { edge_id: 'e1', revision_id: 'rev-1', source_anomaly_id: 'node-A', target_anomaly_id: 'node-B' }
const other = { edge_id: 'e2', revision_id: 'rev-2', source_anomaly_id: 'code-C', target_anomaly_id: 'code-D' }
beforeEach(() => {
  vi.resetAllMocks()
  api.pendingEdges.mockResolvedValue({ items: [{ ...edge }, { ...other }] })
  api.approveBatch.mockResolvedValue({ approved: 2, already_approved: 0 })
})

type State = { preview(): Promise<void>; approve(): Promise<void>; confirmed: Ref<boolean> }
type ReviewToken = string | typeof LOCAL_REVIEW_SESSION
async function panel(act?: (state: State, props: { token: ReviewToken }) => Promise<void>, token: ReviewToken = credential) {
  const changed = vi.fn()
  const expired = vi.fn()
  const props = reactive<{ token: ReviewToken }>({ token })
  const component = OkbBatchApproval as unknown as { setup(p: unknown, ctx: unknown): State }
  const app = createSSRApp(defineComponent({ ...component, setup(_, ctx) {
    const state = component.setup(props, ctx)
    onServerPrefetch(async () => { await act?.(state, props) })
    return state
  } }), { token, onChanged: changed, onExpired: expired })
  const html = await renderToString(app)
  expect(html).not.toContain(credential)
  return { html, changed, expired }
}

const disabledApprove = /<button\b[^>]*\sdisabled\b[^>]*>批量签发<\/button>/

it('本地会话原样预览，须先确认再签发，不生成字符串凭证', async () => {
  const { changed, expired } = await panel(async s => {
    await s.preview(); await s.approve()
    expect(api.approveBatch).not.toHaveBeenCalled()
    s.confirmed.value = true
    expect(api.approveBatch).not.toHaveBeenCalled()
    await s.approve()
  }, LOCAL_REVIEW_SESSION)
  expect(api.pendingEdges).toHaveBeenCalledExactlyOnceWith(LOCAL_REVIEW_SESSION)
  expect(api.approveBatch).toHaveBeenCalledExactlyOnceWith(expect.any(Object), LOCAL_REVIEW_SESSION)
  expect(changed).toHaveBeenCalledTimes(1); expect(expired).not.toHaveBeenCalled()
})

it.each([401, 403])('本地会话预览或签发遇到 %i 时发出 expired 并丢弃预览', async status => {
  for (const action of ['preview', 'approve'] as const) {
    const { changed, expired, html } = await panel(async s => {
      if (action === 'approve') {
        await s.preview(); s.confirmed.value = true
        api.approveBatch.mockRejectedValueOnce({ status })
      } else api.pendingEdges.mockRejectedValueOnce({ status })
      await s[action](); await s.approve()
    }, LOCAL_REVIEW_SESSION)
    expect(changed).not.toHaveBeenCalled(); expect(expired).toHaveBeenCalledTimes(1)
    expect(html).not.toContain('rev-1'); expect(html).toMatch(disabledApprove)
  }
  expect(api.approveBatch).toHaveBeenCalledTimes(1)
})

it.each([credential, '   '])('预览前显示禁用的批量签发按钮，不读取也不提交', async token => {
  const { html } = await panel(async s => {
    if (!token.trim()) await s.preview()
    await s.approve()
  }, token)
  expect(html).toMatch(disabledApprove)
  expect(api.pendingEdges).not.toHaveBeenCalled()
  expect(api.approveBatch).not.toHaveBeenCalled()
})
it('非空预览经确认后才启用批量签发，确认本身不提交', async () => {
  const { html } = await panel(async s => { await s.preview(); s.confirmed.value = true })
  expect(html).toMatch(/<button\b[^>]*>批量签发<\/button>/)
  expect(html).not.toMatch(disabledApprove)
  expect(api.approveBatch).not.toHaveBeenCalled()
})
it.each([
  [401, '凭证无效'], [403, '权限不足'], [404, '当前 OKB 后端未提供批量签发接口（404）'],
] as const)('预览失败时显示 %i 对应提示，不提交', async (status, message) => {
  api.pendingEdges.mockRejectedValueOnce({ status, message: credential })
  const { html } = await panel(async s => { await s.preview(); await s.approve() })
  expect(html).toContain(message)
  expect(html).toMatch(disabledApprove)
  expect(api.approveBatch).not.toHaveBeenCalled()
})
it('显式预览全部端点与版本，未确认不提交', async () => {
  const { html } = await panel(async s => { await s.preview(); await s.approve() })
  for (const text of ['2 项', 'node-A', 'node-B', 'code-C', 'code-D', 'rev-1', 'rev-2']) expect(html).toContain(text)
  expect(html).toMatch(disabledApprove)
  expect(api.pendingEdges).toHaveBeenCalledExactlyOnceWith(credential)
  expect(api.approveBatch).not.toHaveBeenCalled()
})
it('空预览不能签发', async () => {
  api.pendingEdges.mockResolvedValue({ items: [] })
  const { html } = await panel(async s => { await s.preview(); s.confirmed.value = true; await s.approve() })
  expect(html).toContain('0 项'); expect(html).toMatch(disabledApprove)
  expect(api.approveBatch).not.toHaveBeenCalled()
})
it('锁定重复操作，瞬态失败重试使用同批次同版本，成功只通知一次', async () => {
  const source = { ...edge }
  api.pendingEdges.mockResolvedValue({ items: [source] })
  api.approveBatch.mockRejectedValueOnce(new Error(credential))
  const { changed } = await panel(async s => {
    await Promise.all([s.preview(), s.preview()]); source.revision_id = 'new-revision'
    s.confirmed.value = true
    await Promise.all([s.approve(), s.approve(), s.preview()]); await s.approve(); await s.approve()
  })
  const calls = api.approveBatch.mock.calls
  expect(calls).toHaveLength(2); expect(calls[1]).toEqual(calls[0])
  expect(calls[0]).toEqual([{ batch_id: expect.stringMatching(/\S+/), items: [{ edge_id: 'e1', revision_id: 'rev-1' }] }, credential])
  expect(api.pendingEdges).toHaveBeenCalledTimes(1); expect(changed).toHaveBeenCalledTimes(1)
})
it('409 后强制手动重新预览、重新确认并建立新批次', async () => {
  api.approveBatch.mockRejectedValueOnce({ status: 409, message: credential })
  const { changed } = await panel(async s => {
    await s.preview(); s.confirmed.value = true; await s.approve(); await s.approve()
    expect(api.pendingEdges).toHaveBeenCalledTimes(1); expect(api.approveBatch).toHaveBeenCalledTimes(1)
    await s.preview(); await s.approve(); expect(api.approveBatch).toHaveBeenCalledTimes(1)
    s.confirmed.value = true; await s.approve()
  })
  expect(api.approveBatch.mock.calls[1][0].batch_id).not.toBe(api.approveBatch.mock.calls[0][0].batch_id)
  expect(changed).toHaveBeenCalledTimes(1)
})
it.each(['preview', 'approve'] as const)('凭证切走又切回仍忽略旧 %s 回调', async action => {
  let release!: () => void
  const delayed = new Promise<void>(resolve => { release = resolve })
  const { html, changed } = await panel(async (s, p) => {
    if (action === 'approve') { await s.preview(); s.confirmed.value = true; api.approveBatch.mockReturnValueOnce(delayed) }
    else api.pendingEdges.mockReturnValueOnce(delayed.then(() => ({ items: [edge] })))
    const pending = s[action]()
    p.token = 'different-test-token'; p.token = credential
    release(); await pending
  })
  expect(html).not.toContain('rev-1'); expect(changed).not.toHaveBeenCalled()
})
