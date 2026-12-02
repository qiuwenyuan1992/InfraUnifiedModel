import { createSSRApp, defineComponent, h, inject, provide, type Ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import ElementPlus, { ID_INJECTION_KEY } from 'element-plus'
import { expect, it, vi } from 'vitest'
import OkbConsole from './OkbConsole.vue'
import type { KnowledgeRow, ScenarioDetail } from '../api/okb'

vi.mock('echarts', () => ({}))
vi.mock('../api/okb', () => ({ okbApi: {
  scenarioCards: async () => ({ scenarios: [] }), knowledge: async () => ({ rows: [] }),
  reviewQueue: async () => ({ edges: [] }),
} }))

// SSR 不会弹出对话框或计算表格布局；替身只转交真实表格行给组件的单元格插槽。
const Dialog = defineComponent({ inheritAttrs: false, props: ['modelValue'], setup: (p, { slots }) => () => p.modelValue ? slots.default?.() : null })
const Table = defineComponent({ inheritAttrs: false, props: ['data'], setup(p, { slots }) {
  provide('rows', p.data)
  return () => slots.default?.()
} })
const Column = defineComponent({ inheritAttrs: false, setup(_, { slots }) {
  const rows = inject<KnowledgeRow[]>('rows', [])
  return () => rows.map(row => h('section', { 'data-row': row.id }, slots.default?.({ row })))
} })

const common = { status: 'draft', revision_id: 'revision', updated_at: '' } as const
const detail: ScenarioDetail = {
  scenario: { code: 'fixture', name: '合成场景', domain: 'network', description: '', node_count: 2,
    edge_count: 1, curated_edges: 0, draft_edges: 1, alert_count: 0, mitigation_count: 0 },
  nodes: [
    { ...common, id: 't', kind: 'anomaly', stable_code: 'target.key', name: '服务端观测名称' },
    { ...common, id: 's', kind: 'anomaly', stable_code: 'source.key', name: '服务端原因名称' },
  ],
  edges: [{ ...common, id: 'edge', kind: 'rule', edge_type: 'indicate', source_code: 'source.key', target_code: 'target.key', conditions: [] }],
}

type State = { scenarioDetail: Ref<ScenarioDetail>; scenarioVisible: Ref<boolean> }
async function relationText(edge: Partial<ScenarioDetail['edges'][number]>) {
  const original = OkbConsole as unknown as { setup(p: unknown, c: unknown): State }
  const component = defineComponent({ ...original,
    components: { ElDialog: Dialog, ElTable: Table, ElTableColumn: Column },
    setup(props, ctx) {
      const state = original.setup(props, ctx)
      state.scenarioDetail.value = { ...detail, edges: [{ ...detail.edges[0]!, ...edge }] }
      state.scenarioVisible.value = true
      return state
    },
  })
  const app = createSSRApp(component, { page: 'okb:list' }).use(ElementPlus)
  app.provide(ID_INJECTION_KEY, { prefix: 1, current: 0 })
  const html = await renderToString(app)
  return Array.from(html.matchAll(/<section data-row="edge"[^>]*>([\s\S]*?)<\/section>/g),
    match => match[1]!.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim()).join(' ')
}

it('按服务端节点名和方向展示 indicate，保留待验证条件、中文通道及原始机器键', async () => {
  const text = await relationText({ conditions: [{ fact_key: 'failed_ping_channel', op: 'eq', value: 'outband' }] })
  expect(text).toMatch(/服务端原因名称\s*可能表现为\s*服务端观测名称/)
  for (const part of ['待验证', '失败的 Ping 通道', '带外', 'failed_ping_channel', 'source.key', 'target.key']) expect(text).toContain(part)
})

it('已发布关系提供治理入口，不再直接确认或否决', async () => {
  const text = await relationText({ status: 'curated' })
  expect(text).toContain('版本与提案')
  expect(text).not.toMatch(/确认|否决/)
})

it('其他场景直接展示知识返回的核验说明，不需要前端另建条件表', async () => {
  const text = await relationText({ conditions: [{ fact_key: 'drive_is_member', label: '故障盘是在役成员盘', op: 'eq', value: 'yes' }] })
  expect(text).toContain('故障盘是在役成员盘 = 是')
  expect(text).toContain('drive_is_member')
})

it('没有节点名或条件词典条目时保留编码、未知条件键、运算符和值', async () => {
  const text = await relationText({ target_code: 'unlisted.target', conditions: [{ fact_key: 'future.probe', op: 'gte', value: 37 }] })
  expect(text).toMatch(/服务端原因名称\s*可能表现为\s*unlisted\.target/)
  expect(text).toMatch(/future\.probe\s+gte\s+37/)
  expect(text).not.toContain('failed_ping_channel')
})
