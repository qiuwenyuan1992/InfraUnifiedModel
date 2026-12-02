import { createSSRApp, defineComponent, onServerPrefetch } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import Workbench from './OkbReviewWorkbench.vue'

const api = vi.hoisted(() => ({ probePendingEdges: vi.fn(), pendingEdges: vi.fn(), approveBatch: vi.fn() }))
vi.mock('../api/okb', () => ({ okbApi: api, LOCAL_REVIEW_SESSION: Symbol('local-review-session') }))
// SSR 不触发 mounted；在同一次渲染中等待实际注册的挂载回调。
vi.mock('vue', async original => {
  const vue = await original<typeof import('vue')>()
  return { ...vue, onMounted: vue.onServerPrefetch }
})
beforeEach(() => vi.resetAllMocks())
afterEach(() => vi.unstubAllGlobals())

type State = { probe(): Promise<void>; expireSession(): void }
async function render(afterProbe?: (s: State) => void | Promise<void>) {
  const component = Workbench as unknown as { setup(p: unknown, ctx: unknown): State }
  const app = createSSRApp(defineComponent({ ...component, setup(props, ctx) {
    const state = component.setup(props, ctx)
    if (afterProbe) onServerPrefetch(async () => { await Promise.resolve(); await afterProbe(state) })
    return state
  } }), { initialEdgeId: '' })
  app.component('ElButton', defineComponent({ template: '<button><slot /></button>' }))
  const html = await renderToString(app)
  expect(api.pendingEdges).not.toHaveBeenCalled()
  expect(api.approveBatch).not.toHaveBeenCalled()
  return html
}

it.each([
  [{ status: 404 }, '当前 OKB 后端未提供批量签发接口（404）'],
  [{ status: 503 }, '服务器错误（503）'],
  [new TypeError('fetch failed'), '网络连接失败'],
] as const)('探测失败时保留禁用入口，不引导输入凭证：%s', async (error, message) => {
  api.probePendingEdges.mockRejectedValue(error)
  const html = await render()
  expect(api.probePendingEdges).toHaveBeenCalledExactlyOnceWith()
  expect(html).toContain(message)
  expect(html).toMatch(/<button[^>]*disabled[^>]*>批量签发<\/button>/)
  expect(html).not.toContain('type="password"')
  expect(html).toContain('重新检测')
})

it.each(['127.0.0.1', 'localhost', '[::1]'])('本机 %s 未启用免登录时允许重新检测，不要求填写凭证', async hostname => {
  vi.stubGlobal('location', { hostname })
  api.probePendingEdges.mockRejectedValue({ status: 401 })
  const html = await render()
  expect(html).not.toContain('type="password"')
  expect(html).toContain('当前后端未启用本机免登录审核')
  expect(html).toContain('重新检测')
})

it.each([200, 401, 403])('共享站点 HTTP %s 只确认路由，不代表已登录', async status => {
  vi.stubGlobal('location', { hostname: 'okb.example' })
  if (status === 200) api.probePendingEdges.mockResolvedValue(false)
  else api.probePendingEdges.mockRejectedValue({ status })
  const html = await render()
  expect(api.probePendingEdges).toHaveBeenCalledExactlyOnceWith()
  expect(html).toContain('使用凭证')
  expect(html).toContain('type="password"')
  expect(html).not.toContain('已登录')
})

it('探测确认本地模式后隐藏凭证表单，启用预览但不自动签核', async () => {
  api.probePendingEdges.mockResolvedValue(true)
  const html = await render()
  expect(html).toContain('本机审核无需登录')
  expect(html).not.toContain('<form')
  expect(html).toMatch(/<button\b(?![^>]*\bdisabled\b)[^>]*>预览全部待签发关系/)
  expect(html).toMatch(/<button[^>]*disabled[^>]*>批量签发<\/button>/)
})

it('本地会话过期后关闭审核操作，不显示凭证表单或重试按钮', async () => {
  api.probePendingEdges.mockResolvedValue(true)
  const html = await render(s => s.expireSession())
  expect(html).toContain('本机审核不可用')
  expect(html).not.toContain('<form')
  expect(html).not.toContain('预览全部待签发关系')
  expect(html).not.toContain('重新检测')
})

it('手动重试可恢复凭证操作，进行中的重复重试不再请求', async () => {
  api.probePendingEdges.mockRejectedValueOnce(new TypeError()).mockRejectedValueOnce({ status: 401 })
  expect(await render(async s => { await Promise.all([s.probe(), s.probe()]) })).toContain('type="password"')
  expect(api.probePendingEdges.mock.calls).toEqual([[], []])
})
