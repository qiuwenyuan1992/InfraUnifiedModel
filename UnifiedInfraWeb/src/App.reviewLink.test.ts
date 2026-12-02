import { effectScope, ref, type Ref } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import App from './App.vue'
import { reviewHash } from './services/reviewLink'

vi.mock('vue', async original => ({ ...await original<typeof import('vue')>(),
  onMounted: (fn: () => void) => fn(), onBeforeUnmount: () => {}, useSSRContext: () => ({}),
}))
vi.mock('./composables/useManagement', () => ({ useManagement: () => ({ section: ref('rounds') }) }))
afterEach(() => vi.unstubAllGlobals())

it('直接打开或切换到审核链接不发登录请求', () => {
  const events = new EventTarget()
  const location = { hash: reviewHash, pathname: '/', search: '' }
  vi.stubGlobal('window', { location, history: { pushState: vi.fn() }, addEventListener: events.addEventListener.bind(events) })
  const fetch = vi.fn(); vi.stubGlobal('fetch', fetch)
  const scope = effectScope()
  const component = App as unknown as { setup(p: object, ctx: object): { section: Ref<string> } }
  try {
    const state = scope.run(() => component.setup({}, { expose() {} }))!
    expect(state.section.value).toBe('okb:review')
    location.hash = ''; events.dispatchEvent(new Event('hashchange')); expect(state.section.value).toBe('rounds')
    location.hash = reviewHash; events.dispatchEvent(new Event('hashchange')); expect(state.section.value).toBe('okb:review')
    expect(fetch).not.toHaveBeenCalled()
  } finally { scope.stop() }
})
