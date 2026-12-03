import { createSSRApp, defineComponent, onServerPrefetch, type Ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { beforeEach, expect, it, vi } from 'vitest'
import { LOCAL_REVIEW_SESSION } from '../api/okb'
import OkbKnowledgeAddition from './OkbKnowledgeAddition.vue'

const api = vi.hoisted(() => ({
  probePendingEdges: vi.fn(),
  knowledgeGaps: vi.fn(),
  edgeCandidates: vi.fn(),
  createEdgeCandidate: vi.fn(),
  decideEdgeCandidate: vi.fn(),
}))
vi.mock('../api/okb', () => ({ okbApi: api, LOCAL_REVIEW_SESSION: Symbol('local-review-session') }))
const credential = 'synthetic-addition-token'
const gap = { gap_id: 'gap-0001', anomaly_code: 'power.psu.fault', diagnosis_ref: 'diagnosis:T30-1', notes: '知识空白', status: 'pending' as const, candidate_id: '', operator_id: 'anonymous', created_at: '2026-12-02T10:00:00Z' }
const candidate = { candidate_id: 'cand-0001', source_stable_code: 'power.psu.fault', target_stable_code: 'server.sys.crash.unexpected', edge_kind: 'causal' as const, edge_type: 'trigger' as const, reason: '演练提案', gap_id: 'gap-0001', status: 'pending' as const, proposed_by: 'anonymous', reviewed_by: '', review_reason: '', published_edge_id: '', published_revision_id: '' }
const approvedCandidate = { ...candidate, status: 'approved' as const, reviewed_by: 'expert-1', published_edge_id: 'edge-9f', published_revision_id: 'rev-9f' }

beforeEach(() => {
  vi.resetAllMocks()
  api.probePendingEdges.mockResolvedValue(true)
  api.knowledgeGaps.mockResolvedValue({ items: [{ ...gap }] })
  api.edgeCandidates.mockResolvedValue({ items: [{ ...candidate }] })
  api.decideEdgeCandidate.mockImplementation((_id: string, decision: string) =>
    Promise.resolve(decision === 'approve' ? { ...approvedCandidate } : { ...candidate, status: 'rejected' as const, reviewed_by: 'expert-1', review_reason: '依据不足' }))
})

type FormState = { source_stable_code: string; target_stable_code: string; edge_kind: 'causal' | 'same_event' | 'same_family'; edge_type: 'trigger' | 'indicate' | 'mitigate' | 'prevent'; reason: string; gap_id: string }
type State = {
  probe(): Promise<void>
  load(): Promise<void>
  decide(row: { candidate_id: string; status: string }, decision: 'approve' | 'reject', reason: string): Promise<void>
  submitProposal(): Promise<void>
  useToken(): void
  route: Ref<'checking' | 'local' | 'credential'>
  token: Ref<string>
  tokenEntry: Ref<string>
  approvingId: Ref<string>
  rejectingId: Ref<string>
  rejectReason: Ref<string>
  form: Ref<FormState>
  showForm: Ref<boolean>
  message: Ref<string>
  formMessage: Ref<string>
}
const component = OkbKnowledgeAddition as unknown as { setup(p: unknown, ctx: unknown): State }

async function panel(act?: (state: State) => Promise<void>) {
  const changed = vi.fn()
  const expired = vi.fn()
  const app = createSSRApp(defineComponent({ ...component, setup(_, ctx) {
    const state = component.setup({ localSession: LOCAL_REVIEW_SESSION }, ctx)
    onServerPrefetch(async () => { await act?.(state) })
    return state
  } }), { onChanged: changed, onExpired: expired })
  const html = await renderToString(app)
  expect(html).not.toContain(credential)
  return { html, changed, expired }
}

it('本地会话探测成功后自动加载空白与候选两队列', async () => {
  const { html } = await panel(async s => { await s.probe() })
  expect(api.probePendingEdges).toHaveBeenCalledTimes(1)
  expect(api.knowledgeGaps).toHaveBeenCalledExactlyOnceWith('pending', LOCAL_REVIEW_SESSION)
  expect(api.edgeCandidates).toHaveBeenCalledExactlyOnceWith('pending', LOCAL_REVIEW_SESSION)
  for (const text of ['power.psu.fault', '演练提案']) expect(html).toContain(text)
})

it('后端无本机会话时回退凭证路线：探测后不读队列，凭证只随请求发送不进 DOM', async () => {
  api.probePendingEdges.mockResolvedValue(false)
  const { html } = await panel(async s => {
    await s.probe()
    expect(api.knowledgeGaps).not.toHaveBeenCalled()
    s.tokenEntry.value = credential
    s.useToken()
  })
  expect(api.knowledgeGaps).toHaveBeenCalledExactlyOnceWith('pending', credential)
  expect(html).not.toContain(credential)
  expect(html).toContain('专家凭证')
})

it('候选通过需两步确认：仅点“通过”不提交，确认后落 draft 边并刷新两队列、通知清单失效', async () => {
  const { changed } = await panel(async s => {
    await s.probe()
    s.approvingId.value = 'cand-0001'
    expect(api.decideEdgeCandidate).not.toHaveBeenCalled()
    await s.decide(candidate, 'approve', '')
  })
  expect(api.decideEdgeCandidate).toHaveBeenCalledExactlyOnceWith('cand-0001', 'approve', '', LOCAL_REVIEW_SESSION)
  expect(api.knowledgeGaps).toHaveBeenCalledTimes(2) // 初载 + 裁决后重读
  expect(api.edgeCandidates).toHaveBeenCalledTimes(2)
  expect(changed).toHaveBeenCalledTimes(1)
})

it('驳回空理由不提交；填理由后提交并留痕', async () => {
  const { html } = await panel(async s => {
    await s.probe()
    s.rejectingId.value = 'cand-0001'
    await s.decide(candidate, 'reject', '')
    expect(api.decideEdgeCandidate).not.toHaveBeenCalled()
    s.rejectReason.value = '依据不足，出处缺失'
    await s.decide(candidate, 'reject', '依据不足，出处缺失')
  })
  expect(api.decideEdgeCandidate).toHaveBeenCalledExactlyOnceWith('cand-0001', 'reject', '依据不足，出处缺失', LOCAL_REVIEW_SESSION)
  expect(html).toContain('已驳回')
})

it('裁决遇 409 冲突：自动重读队列、提示状态变化、不通知清单失效', async () => {
  api.decideEdgeCandidate.mockRejectedValueOnce({ status: 409 })
  const { changed } = await panel(async s => {
    await s.probe()
    await s.decide(candidate, 'approve', '')
    expect(s.message.value).toContain('409')
  })
  expect(api.knowledgeGaps).toHaveBeenCalledTimes(2)
  expect(changed).not.toHaveBeenCalled()
})

it.each([401, 403])('本机会话遇 %i：收回会话、清空队列并发出 expired', async status => {
  api.knowledgeGaps.mockRejectedValueOnce({ status })
  const { changed, expired } = await panel(async s => {
    await s.probe()
    await s.load()
    expect(s.route.value).toBe('credential')
  })
  expect(expired).toHaveBeenCalledTimes(1)
  expect(changed).not.toHaveBeenCalled()
})

it('提案表单：必填缺失不提交；合法提案走诊断可写通道（不带治理凭据）', async () => {
  const { html } = await panel(async s => {
    await s.probe()
    s.showForm.value = true
    s.form.value = { source_stable_code: 'power.psu.fault', target_stable_code: '', reason: '', edge_kind: 'causal', edge_type: 'trigger', gap_id: '' }
    await s.submitProposal()
    expect(api.createEdgeCandidate).not.toHaveBeenCalled()
    expect(s.formMessage.value).toContain('必填')
    s.form.value = { source_stable_code: 'power.psu.fault', target_stable_code: 'server.sys.crash.unexpected', reason: '演练：PSU 故障断电致整机宕机', edge_kind: 'causal', edge_type: 'trigger', gap_id: '' }
    api.createEdgeCandidate.mockResolvedValueOnce({ ...candidate })
    await s.submitProposal()
  })
  expect(api.createEdgeCandidate).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ source_stable_code: 'power.psu.fault', target_stable_code: 'server.sys.crash.unexpected', reason: expect.any(String) }))
  expect(html).toContain('候选已提交') // 提交成功反馈（el-button 在 SSR harness 中为占位，断言走原生文本）
})

it('无凭证（探测失败且未输入）时加载按钮不读队列', async () => {
  api.probePendingEdges.mockResolvedValue(false)
  const { html } = await panel(async s => {
    await s.probe()
    await s.load()
  })
  expect(api.knowledgeGaps).not.toHaveBeenCalled()
  expect(html).toContain('专家凭证')
})
