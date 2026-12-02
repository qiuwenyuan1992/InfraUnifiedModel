import { createSSRApp, defineComponent, onServerPrefetch, type Ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { beforeEach, expect, it, vi } from 'vitest'
import OkbEdgeGovernance from './OkbEdgeGovernance.vue'
import { LOCAL_REVIEW_SESSION } from '../api/okb'

const api = vi.hoisted(() => ({ edgeGovernance: vi.fn(), createEdgeProposal: vi.fn(), decideEdgeProposal: vi.fn() }))
vi.mock('../api/okb', () => ({ okbApi: api, LOCAL_REVIEW_SESSION: Symbol('local-review-session') }))
const credential = 'synthetic-test-token'
const proposal = { proposal_id: 'p1', status: 'pending', base_revision_id: 'v2', conditions: [], time_constraints: '2s', reason: '样例' }
const current = { revision_id: 'v2', conditions: [{ fact_key: 'synthetic', op: 'eq', value: true }], time_constraints: '1s' }
const fixture = { ...current, edge_id: 'edge-1', history: [{ revision_id: 'v1', content_snapshot: '{"TimeConstraints":"早期约束"}' }], proposals: [proposal] }
beforeEach(() => {
  vi.resetAllMocks()
  api.edgeGovernance.mockResolvedValue(fixture)
})

// 用本项目既有 SSR 渲染方式驱动表单状态和操作；API 全部使用替身。
type State = { conditionText: Ref<string>; timing: Ref<string>; reason: Ref<string>; reviewReasons: Ref<Record<string,string>>;
  canSubmit: Ref<unknown>; load(): Promise<void>; submit(): Promise<void> | undefined; decide(p: typeof proposal, decision: 'approve' | 'reject'): Promise<void> | undefined }
async function panel(act?: (state: State) => Promise<void> | void, token: string | typeof LOCAL_REVIEW_SESSION = credential) {
  const changed = vi.fn(), expired = vi.fn()
  const original = OkbEdgeGovernance as unknown as { setup(p: unknown, ctx: unknown): State }
  const app = createSSRApp(defineComponent({ ...original, setup(props, ctx) {
    const state = original.setup(props, ctx)
    onServerPrefetch(async () => { await Promise.resolve(); await act?.(state) })
    return state
  } }), { edgeId: 'edge-1', token, onChanged: changed, onExpired: expired })
  const html = await renderToString(app)
  expect(html).not.toContain(credential)
  return { html, changed, expired }
}

it('原样传递本地会话给读取、提案和审核 API', async () => {
  await panel(async s => {
    s.timing.value = '4s'; s.reason.value = '修改样例'; await s.submit()
    await s.decide(proposal, 'approve')
  }, LOCAL_REVIEW_SESSION)
  expect(api.edgeGovernance).toHaveBeenCalledWith('edge-1', LOCAL_REVIEW_SESSION)
  expect(api.createEdgeProposal).toHaveBeenCalledWith('edge-1', expect.any(Object), LOCAL_REVIEW_SESSION)
  expect(api.decideEdgeProposal).toHaveBeenCalledWith('edge-1', 'p1', expect.any(Object), LOCAL_REVIEW_SESSION)
})
it.each([401, 403])('本地会话读取或写入遇到 %i 时通知过期并清除详情', async status => {
  api.edgeGovernance.mockRejectedValueOnce({ status })
  expect((await panel(undefined, LOCAL_REVIEW_SESSION)).expired).toHaveBeenCalledTimes(1)
  api.decideEdgeProposal.mockRejectedValueOnce({ status })
  const { html, expired, changed } = await panel(s => s.decide(proposal, 'approve'), LOCAL_REVIEW_SESSION)
  expect(expired).toHaveBeenCalledTimes(1); expect(changed).not.toHaveBeenCalled()
  expect(html).not.toContain('当前正式版本')
  api.edgeGovernance.mockRejectedValueOnce({ status })
  expect((await panel()).expired).not.toHaveBeenCalled()
})
it('忽略新读取之后才返回的本地审核 401', async () => {
  let reject!: (error: unknown) => void
  api.decideEdgeProposal.mockReturnValueOnce(new Promise((_, fail) => { reject = fail }))
  const { expired, html } = await panel(async s => {
    const pending = s.decide(proposal, 'approve'); await s.load()
    reject({ status: 401 }); await pending
  }, LOCAL_REVIEW_SESSION)
  expect(expired).not.toHaveBeenCalled(); expect(html).toContain('当前正式版本')
})
it('没有凭证时不请求受保护数据', async () => {
  expect((await panel(undefined, '')).html).toContain('凭证')
  expect(api.edgeGovernance).not.toHaveBeenCalled()
})
it('并列展示正式版本、历史和提案；编辑显示新旧值而不改变正式内容', async () => {
  const { html } = await panel(s => {
    expect(s.canSubmit.value).toBeFalsy()
    s.conditionText.value = '[]'; s.timing.value = '5s'; s.reason.value = '修改样例'
  })
  expect(api.edgeGovernance).toHaveBeenCalledWith('edge-1', credential)
  for (const text of ['v1', 'v2', '早期约束', '待审核', 'p1', '原：1s', '新：5s', 'synthetic']) expect(html).toContain(text)
})
it('只提交相对指定正式版本的有效变更，成功后重读并通知父组件', async () => {
  const { changed } = await panel(async s => {
    s.reason.value = ' 提议清空条件 '
    s.conditionText.value = '[{"value":true,"op":"eq","fact_key":"synthetic"}]'; await s.submit()
    s.conditionText.value = '[{}]'; await s.submit()
    expect(api.createEdgeProposal).not.toHaveBeenCalled()
    s.conditionText.value = '[]'; await s.submit()
  })
  expect(api.createEdgeProposal).toHaveBeenCalledExactlyOnceWith('edge-1', { base_revision_id: 'v2', conditions: [], time_constraints: '1s', reason: '提议清空条件' }, credential)
  expect(changed).toHaveBeenCalledTimes(1); expect(api.edgeGovernance).toHaveBeenCalledTimes(2)
})
it.each(['approve', 'reject'] as const)('审核 %s 绑定提案；拒绝缺少理由的驳回和过期批准', async decision => {
  const { changed } = await panel(async s => {
    await s.decide({ ...proposal, base_revision_id: 'old' }, 'approve')
    await s.decide(proposal, 'reject')
    expect(api.decideEdgeProposal).not.toHaveBeenCalled()
    s.reviewReasons.value.p1 = '已核验'; await s.decide(proposal, decision)
  })
  expect(api.decideEdgeProposal).toHaveBeenCalledExactlyOnceWith('edge-1', 'p1', { decision, reason: '已核验' }, credential)
  expect(changed).toHaveBeenCalledTimes(1)
})
it('冲突后保留草稿但禁止隐式重提，不回显错误中的凭证', async () => {
  api.createEdgeProposal.mockRejectedValue({ status: 409, message: credential })
  const { html, changed } = await panel(async s => {
    s.reason.value = '样例'; s.timing.value = '5s'; await s.submit(); await s.submit()
  })
  expect(html).toContain('重新读取'); expect(html).toContain('新：5s')
  expect(api.createEdgeProposal).toHaveBeenCalledTimes(1); expect(changed).not.toHaveBeenCalled()
})
