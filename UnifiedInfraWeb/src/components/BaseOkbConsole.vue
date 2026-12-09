<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import * as echarts from 'echarts'
import type { BaseOkbLlmGeneration, BaseOkbLlmStatus, BaseOkbOverview } from '../api/baseokb'
import type { BaseOkbExportManifest, BaseOkbImportSnapshot, BaseOkbReviewStatistics } from '../api/baseokb'
import type { BaseOkbRelation, BaseOkbRule, BaseOkbScenario, BaseOkbType } from '../api/baseokb'
import type { BaseOkbFamily, BaseOkbReviewEvent, BaseOkbScenarioProposal } from '../api/baseokb'
import { baseOkbApi } from '../api/baseokb'

const props = defineProps<{ page: string }>()
const emit = defineEmits<{ (event: 'navigate', page: string): void }>()

const overview = ref<BaseOkbOverview | null>(null)
const overviewError = ref('')
const overviewLoading = ref(false)
const reviewStatistics = ref<BaseOkbReviewStatistics | null>(null)
const importSnapshots = ref<BaseOkbImportSnapshot[]>([])
const exportError = ref('')
const exportLoading = ref(false)
const exportManifest = ref<BaseOkbExportManifest | null>(null)
const selectedScenarioId = ref('')
const selectedScenario = computed(() =>
  scenarios.value.rows.find((row: BaseOkbScenario) => row.scenario_id === selectedScenarioId.value) ?? null
)
const scenarioGraphEl = ref<HTMLDivElement | null>(null)
let scenarioChart: echarts.ECharts | null = null
const layerGraphEl = ref<HTMLDivElement | null>(null)
let layerChart: echarts.ECharts | null = null

const typeFilters = ref({ q: '', domain: '' })
const typePage = ref({ limit: 20, offset: 0 })
const typeRows = ref<BaseOkbType[]>([])
const typeTotal = ref(0)
const typeLoading = ref(false)
const typeError = ref('')

const ruleFilters = ref({ q: '', domain: '', l2_type: '', enabled: '' })
const rulePage = ref({ limit: 20, offset: 0 })
const ruleRows = ref<BaseOkbRule[]>([])
const ruleTotal = ref(0)
const ruleLoading = ref(false)
const ruleError = ref('')

const familyFilters = ref({ q: '', domain: '', review_status: '', confidence: '', l2_type: '' })
const familyPage = ref({ limit: 20, offset: 0 })
const familyRows = ref<BaseOkbFamily[]>([])
const familyTotal = ref(0)
const familyLoading = ref(false)
const familyError = ref('')
const familySort = ref('review_order')
const familyReviewError = ref('')
const familyReviewers = ref<string[]>([])
const familyReviewActor = ref('')
const familyReviewEvents = ref<BaseOkbReviewEvent[]>([])
const familyReviewEventsKey = ref('')
const familyReviewDrafts = ref(new Map<string, { rationale: string; evidence: string }>())

const proposalRows = ref<BaseOkbScenarioProposal[]>([])
const proposalLoading = ref(false)
const proposalError = ref('')
const proposalSaving = ref(false)
const proposalActor = ref('')
const proposalAssignedReviewer = ref('')
const proposalFilter = ref('')
const proposalForm = ref({
  proposal_id: 0,
  base_scenario_id: '',
  scenario_id: '',
  name: '',
  description: '',
  involved_types: [] as string[],
  relation_ids: [] as string[],
  lock_version: 1,
})
const proposalTypeOptions = ref<BaseOkbType[]>([])
const proposalRelationOptions = ref<BaseOkbRelation[]>([])
const proposalScenarioOptions = ref<BaseOkbScenario[]>([])
const proposalValidation = ref<{ status: string; errors: string[]; warnings: string[] }>({
  status: '',
  errors: [],
  warnings: [],
})
const proposalRequest = ref('')
const llmStatus = ref<BaseOkbLlmStatus | null>(null)
const llmGenerating = ref(false)
type ProposalMessage = {
  role: 'user' | 'assistant' | 'system'
  content: string
  generation_id?: number
  model?: string
  usage?: { total_tokens?: number | null; prompt_tokens?: number | null; completion_tokens?: number | null }
}
const proposalMessages = ref<ProposalMessage[]>([])
const proposalHistoryVisible = ref(false)
const llmGenerationRows = ref<BaseOkbLlmGeneration[]>([])
const proposalMerging = ref(false)
const mergedSnapshotId = ref('')
const proposalGraphEl = ref<HTMLDivElement | null>(null)
let proposalChart: echarts.ECharts | null = null

const scenarioFilters = ref({ q: '' })
const scenarioPage = ref({ limit: 20, offset: 0 })
const scenarios = ref<{ rows: BaseOkbScenario[]; total: number }>({ rows: [], total: 0 })
const scenarioLoading = ref(false)
const scenarioError = ref('')

const relationFilters = ref({ q: '', relation_type: '', propagation_kind: '' })
const relationPage = ref({ limit: 20, offset: 0 })
const relationRows = ref<BaseOkbRelation[]>([])
const relationTotal = ref(0)
const relationLoading = ref(false)
const relationError = ref('')

async function loadOverview() {
  overviewLoading.value = true
  overviewError.value = ''
  try {
    overview.value = await baseOkbApi.overview()
  } catch (error) {
    overviewError.value = error instanceof Error ? error.message : String(error)
  } finally {
    overviewLoading.value = false
  }
}

async function loadManagementOverview() {
  await Promise.all([
    loadOverview(),
    (async () => {
      try {
        reviewStatistics.value = await baseOkbApi.reviewStatistics()
      } catch {
        reviewStatistics.value = null
      }
    })(),
    (async () => {
      try {
        const result = await baseOkbApi.importHistory()
        importSnapshots.value = result.rows
      } catch {
        importSnapshots.value = []
      }
    })(),
  ])
}

async function runExport() {
  exportLoading.value = true
  exportError.value = ''
  try {
    exportManifest.value = await baseOkbApi.exportReview()
  } catch (error) {
    exportError.value = error instanceof Error ? error.message : String(error)
  } finally {
    exportLoading.value = false
  }
}

function exportDownloadUrl(fileName: string) {
  return `${exportManifest.value?.download_base}/${fileName}`
}

onMounted(loadOverview)

async function loadTypes() {
  typeLoading.value = true
  typeError.value = ''
  try {
    const result = await baseOkbApi.types({ ...typeFilters.value, ...typePage.value })
    typeRows.value = result.rows
    typeTotal.value = result.total
  } catch (error) {
    typeError.value = error instanceof Error ? error.message : String(error)
  } finally {
    typeLoading.value = false
  }
}

async function loadRules() {
  ruleLoading.value = true
  ruleError.value = ''
  try {
    const result = await baseOkbApi.rules({ ...ruleFilters.value, ...rulePage.value })
    ruleRows.value = result.rows
    ruleTotal.value = result.total
  } catch (error) {
    ruleError.value = error instanceof Error ? error.message : String(error)
  } finally {
    ruleLoading.value = false
  }
}

async function loadFamilies() {
  familyLoading.value = true
  familyError.value = ''
  try {
    const result = await baseOkbApi.families({ ...familyFilters.value, ...familyPage.value })
    familyRows.value = [...result.rows].sort((left, right) => {
      if (familySort.value === 'rule_count') return right.rule_count - left.rule_count
      if (familySort.value === 'enabled_count') return right.enabled_count - left.enabled_count
      return left.review_order - right.review_order
    })
    familyTotal.value = result.total
  } catch (error) {
    familyError.value = error instanceof Error ? error.message : String(error)
  } finally {
    familyLoading.value = false
  }
}

async function loadReviewers() {
  try {
    const result = await baseOkbApi.reviewers()
    familyReviewers.value = result.rows
    if (!familyReviewActor.value && result.rows.length) familyReviewActor.value = result.rows[0]
  } catch {
    familyReviewers.value = []
  }
}

async function loadScenarioProposals() {
  proposalLoading.value = true
  proposalError.value = ''
  try {
    const result = await baseOkbApi.scenarioProposals({
      status: proposalFilter.value,
      limit: 50,
      offset: 0,
    })
    proposalRows.value = result.rows
  } catch (error) {
    proposalError.value = error instanceof Error ? error.message : String(error)
  } finally {
    proposalLoading.value = false
  }
}

async function loadProposalContext() {
  const [types, relations, scenarios] = await Promise.all([
    baseOkbApi.types({ limit: 200, offset: 0 }),
    baseOkbApi.relations({ limit: 200, offset: 0 }),
    baseOkbApi.scenarios({ limit: 200, offset: 0 }),
  ])
  proposalTypeOptions.value = types.rows
  proposalRelationOptions.value = relations.rows
  proposalScenarioOptions.value = scenarios.rows
}

async function loadLlmStatus() {
  try {
    llmStatus.value = await baseOkbApi.llmStatus()
  } catch {
    llmStatus.value = null
  }
}

function resetProposalForm() {
  proposalForm.value = {
    proposal_id: 0,
    base_scenario_id: '',
    scenario_id: '',
    name: '',
    description: '',
    involved_types: [],
    relation_ids: [],
    lock_version: 1,
  }
  proposalValidation.value = { status: '', errors: [], warnings: [] }
  proposalMessages.value = []
  llmGenerationRows.value = []
}

function editProposal(row: BaseOkbScenarioProposal) {
  proposalForm.value = {
    proposal_id: row.proposal_id,
    base_scenario_id: row.base_scenario_id ?? '',
    scenario_id: row.scenario_id,
    name: row.name,
    description: row.description,
    involved_types: row.involved_types,
    relation_ids: row.relation_ids,
    lock_version: row.lock_version,
  }
  proposalValidation.value = {
    status: row.validation_status,
    errors: row.validation_errors.errors,
    warnings: row.validation_errors.warnings,
  }
  void loadProposalHistory(row.proposal_id)
}

async function loadProposalHistory(proposal_id: number) {
  try {
    const result = await baseOkbApi.llmGenerations(proposal_id)
    llmGenerationRows.value = result.rows
    proposalMessages.value = result.rows
      .slice()
      .reverse()
      .flatMap(generation => [
        ...(generation.messages.some(message => message.role === 'user')
          ? [{
              role: 'user' as const,
              content: extractUserRequest(generation.messages.find(message => message.role === 'user')?.content ?? ''),
              generation_id: generation.generation_id,
              model: generation.model,
            }]
          : []),
        {
          role: 'assistant' as const,
          content: generation.error
            ? `生成失败：${generation.error}`
            : summarizeGeneratedDraft(generation.messages.find(message => message.role === 'assistant')?.content ?? generation.output),
          generation_id: generation.generation_id,
          model: generation.model,
          usage: {
            total_tokens: generation.total_tokens,
            prompt_tokens: generation.prompt_tokens,
            completion_tokens: generation.completion_tokens,
          },
        },
      ])
  } catch {
    llmGenerationRows.value = []
    proposalMessages.value = []
  }
}

function proposalLlmRequest(generation_id: number) {
  return llmGenerationRows.value
    .find(generation => generation.generation_id === generation_id)
    ?.messages
    .map(message => `${message.role.toUpperCase()}\n${message.content}`)
    .join('\n\n') ?? ''
}

function proposalLlmResponse(generation_id: number) {
  return llmGenerationRows.value
    .find(generation => generation.generation_id === generation_id)
    ?.messages.find(message => message.role === 'assistant')?.content
    ?? llmGenerationRows.value.find(generation => generation.generation_id === generation_id)?.output
    ?? ''
}

function extractUserRequest(content: string) {
  const normalized = content.replace(/\\\\n/g, '\n').replace(/\\n/g, '\n')
  const marker = 'USER_REQUEST\n'
  const index = normalized.indexOf(marker)
  return index >= 0 ? normalized.slice(index + marker.length) : normalized
}

function summarizeGeneratedDraft(content: string) {
  try {
    const text = content
      .replace(/\\n/g, '\n')
      .replace(/^```json\s*/i, '')
      .replace(/```\s*$/, '')
      .trim()
    const draft = JSON.parse(text)
    return `生成草稿：${draft.name ?? draft.scenario_id ?? ''}。类型 ${draft.involved_types?.length ?? 0} 个，关系 ${draft.relation_ids?.length ?? 0} 条。`
  } catch {
    return content
  }
}

function proposalScenarioLabel(row: BaseOkbScenario) {
  return `${row.name}（${row.scenario_id}）`
}

function proposalTypeLabel(row: BaseOkbType) {
  return `${row.l2_name}（${row.l2_type}）`
}

function proposalRelationLabel(row: BaseOkbRelation) {
  return `${row.from_type} → ${row.to_type}（${row.relation_type} / ${row.relation_id}）`
}

function proposalTypeName(l2Type: string) {
  return proposalTypeOptions.value.find(row => row.l2_type === l2Type)?.l2_name ?? l2Type
}

function proposalRelationDetail(relationId: string) {
  const relation = proposalRelationOptions.value.find(row => row.relation_id === relationId)
  if (!relation) return relationId
  return `${relation.from_type} → ${relation.to_type}（${relation.relation_type}）`
}

const proposalGraphReady = computed(() =>
  proposalForm.value.involved_types.length > 0 || proposalForm.value.relation_ids.length > 0
)

const proposalGraphNodes = computed(() => proposalForm.value.involved_types.map(type => ({
  id: type,
  name: proposalTypeName(type),
  l2_type: type,
  symbolSize: 28,
  itemStyle: { color: '#2f6fa8' },
})))

const proposalGraphEdges = computed(() => proposalForm.value.relation_ids.flatMap(relationId => {
  const relation = proposalRelationOptions.value.find(row => row.relation_id === relationId)
  if (!relation) return []
  return [{
    source: relation.from_type,
    target: relation.to_type,
    relation_id: relation.relation_id,
    relation_type: relation.relation_type,
    conditions: relation.conditions.join(', '),
    lineStyle: {
      color: relation.relation_type === 'trigger' ? '#38a078' : '#d79b35',
      width: 2,
      curveness: 0.12,
      type: relation.relation_type === 'trigger' ? 'solid' : 'dashed',
    },
    symbol: ['none', 'arrow'],
  }]
}))

function ensureProposalChart() {
  if (!proposalGraphEl.value) return null
  const container = proposalGraphEl.value
  if (!container.clientWidth || !container.clientHeight) return null
  if (!proposalChart || proposalChart.isDisposed() || proposalChart.getDom() !== container) {
    proposalChart?.dispose()
    proposalChart = echarts.init(container)
  }
  return proposalChart
}

function renderProposalGraph() {
  if (props.page !== 'baseokb:scenario-proposals' || !proposalGraphReady.value) return
  void nextTick().then(() => {
    requestAnimationFrame(() => {
    const chart = ensureProposalChart()
    if (!chart) return
    chart.resize()
    chart.setOption({
      tooltip: {
        formatter: (params: { dataType: string; data: Record<string, unknown> }) => {
          const data = params.data
          if (params.dataType === 'edge') {
            return `<b>${data.source} → ${data.target}</b><br/>关系：${data.relation_id}<br/>类型：${data.relation_type}<br/>条件：${data.conditions || '无'}`
          }
          return `<b>${data.name}</b><br/>${data.l2_type}`
        },
      },
      series: [{
        type: 'graph', layout: 'force', roam: true, draggable: true,
        force: { repulsion: 420, edgeLength: [90, 180], gravity: 0.08 },
        label: { show: true, position: 'right', fontSize: 11, formatter: (params: { data: { name: string } }) => params.data.name },
        data: proposalGraphNodes.value,
        edges: proposalGraphEdges.value,
        emphasis: { focus: 'adjacency' },
      }],
    }, true)
    })
  })
}

function generateScenarioId(name: string) {
  const normalized = name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '')
  return normalized ? `sc_${normalized}` : ''
}

function proposalDraft() {
  return {
    base_scenario_id: proposalForm.value.base_scenario_id.trim() || undefined,
    scenario_id: proposalForm.value.scenario_id.trim(),
    name: proposalForm.value.name.trim(),
    description: proposalForm.value.description.trim(),
    involved_types: proposalForm.value.involved_types,
    relation_ids: proposalForm.value.relation_ids,
  }
}

async function saveProposalDraft() {
  if (!proposalActor.value) {
    proposalError.value = '请先选择创建人。'
    return
  }
  proposalSaving.value = true
  proposalError.value = ''
  try {
    const draft = proposalDraft()
    if (!proposalForm.value.proposal_id && !draft.scenario_id && draft.name) {
      draft.scenario_id = generateScenarioId(draft.name)
    }
    const result = proposalForm.value.proposal_id
      ? await baseOkbApi.updateScenarioProposal({
          ...draft,
          proposal_id: proposalForm.value.proposal_id,
          actor: proposalActor.value,
          idempotency_key: `scenario-proposal:${proposalForm.value.proposal_id}:update:${proposalForm.value.lock_version}`,
          expected_lock_version: proposalForm.value.lock_version,
        })
      : await baseOkbApi.saveScenarioProposal({
          ...draft,
          actor: proposalActor.value,
          idempotency_key: `scenario-proposal:create:${draft.scenario_id}`,
        })
    proposalForm.value.proposal_id = result.proposal_id
    proposalForm.value.lock_version = Number(result.lock_version ?? 1)
    proposalValidation.value = {
      status: result.validation_status,
      errors: result.errors ?? [],
      warnings: result.warnings ?? [],
    }
    await loadScenarioProposals()
  } catch (error) {
    proposalError.value = error instanceof Error ? error.message : String(error)
  } finally {
    proposalSaving.value = false
  }
}

async function submitProposalForReview() {
  if (!proposalForm.value.proposal_id) {
    proposalError.value = '请先保存提案。'
    return
  }
  if (!proposalActor.value || !proposalAssignedReviewer.value) {
    proposalError.value = '请选择创建人和审核人。'
    return
  }
  proposalSaving.value = true
  proposalError.value = ''
  try {
    await baseOkbApi.submitScenarioProposal({
      proposal_id: proposalForm.value.proposal_id,
      actor: proposalActor.value,
      assigned_reviewer: proposalAssignedReviewer.value,
      expected_lock_version: proposalForm.value.lock_version,
      idempotency_key: `scenario-proposal:${proposalForm.value.proposal_id}:submit`,
    })
    await loadScenarioProposals()
  } catch (error) {
    proposalError.value = error instanceof Error ? error.message : String(error)
  } finally {
    proposalSaving.value = false
  }
}

async function generateProposal() {
  if (!proposalActor.value) {
    proposalError.value = '请先选择创建人。'
    return
  }
  if (!proposalRequest.value.trim()) {
    proposalError.value = '请描述要创建或调整的场景。'
    return
  }
  llmGenerating.value = true
  proposalError.value = ''
  try {
    const draft = proposalForm.value.proposal_id
      ? {
          ...proposalDraft(),
          proposal_id: proposalForm.value.proposal_id,
          lock_version: proposalForm.value.lock_version,
        }
      : undefined
    const result = await baseOkbApi.generateScenarioProposal({
      request: proposalRequest.value.trim(),
      actor: proposalActor.value,
      idempotency_key: `scenario-proposal:generate:${Date.now()}`,
      current_draft: draft,
    })
    if (result.llm) {
      llmGenerationRows.value = [{
        generation_id: result.llm.generation_id,
        actor: proposalActor.value,
        prompt_version: result.llm.prompt_version,
        model: result.llm.model,
        context_sha256: '',
        output_sha256: '',
        proposal_id: result.proposal_id,
        total_tokens: result.llm.usage.total_tokens ?? null,
        prompt_tokens: result.llm.usage.prompt_tokens ?? null,
        completion_tokens: result.llm.usage.completion_tokens ?? null,
        error: '',
        created_at: '',
        output: result.llm.output,
        messages: result.llm.messages,
      }]
    } else {
      llmGenerationRows.value = []
    }
    proposalForm.value = {
      proposal_id: result.proposal_id,
      base_scenario_id: result.proposal?.base_scenario_id ?? '',
      scenario_id: result.proposal?.scenario_id ?? '',
      name: result.proposal?.name ?? '',
      description: result.proposal?.description ?? '',
      involved_types: result.proposal?.involved_types ?? [],
      relation_ids: result.proposal?.relation_ids ?? [],
      lock_version: Number(result.lock_version ?? 1),
    }
    proposalValidation.value = {
      status: result.validation_status,
      errors: result.errors ?? [],
      warnings: result.warnings ?? [],
    }
    await loadScenarioProposals()
    if (result.llm) {
      proposalMessages.value.push(
        {
          role: 'user',
          content: proposalRequest.value.trim(),
          generation_id: result.llm.generation_id,
          model: result.llm.model,
        },
        {
          role: 'assistant',
          content: `已生成并校验草稿 ${result.proposal?.scenario_id ?? ''}，状态：${result.validation_status}。使用类型：${(result.proposal?.involved_types ?? []).map(type => `${proposalTypeName(type)}（${type}）`).join('、') || '无'}。使用关系：${(result.proposal?.relation_ids ?? []).map(relation => `${proposalRelationDetail(relation)} / ${relation}`).join('、') || '无'}`,
          generation_id: result.llm.generation_id,
          model: result.llm.model,
          usage: result.llm.usage,
        },
      )
    }
    proposalRequest.value = ''
  } catch (error) {
    proposalError.value = error instanceof Error ? error.message : String(error)
  } finally {
    llmGenerating.value = false
  }
}

async function mergeProposals() {
  if (!proposalActor.value) {
    proposalError.value = '请先选择操作人。'
    return
  }
  proposalMerging.value = true
  proposalError.value = ''
  try {
    const result = await baseOkbApi.mergeScenarioProposals({
      actor: proposalActor.value,
      idempotency_key: `scenario-proposal:merge:${Date.now()}`,
    })
    mergedSnapshotId.value = result.snapshot_id
    await loadScenarioProposals()
  } catch (error) {
    proposalError.value = error instanceof Error ? error.message : String(error)
  } finally {
    proposalMerging.value = false
  }
}

async function loadReviewEvents(row: BaseOkbFamily) {
  try {
    const result = await baseOkbApi.reviewEvents({ subject_type: 'family', subject_id: row.family_type })
    familyReviewEvents.value = result.rows
  } catch {
    familyReviewEvents.value = []
  }
}

function reviewState(row: BaseOkbFamily): string {
  return row.review_task?.state ?? 'unreviewed'
}

async function createFamilyReview(row: BaseOkbFamily) {
  if (!familyReviewActor.value) {
    familyReviewError.value = '请先填写审核人。'
    return
  }
  familyReviewError.value = ''
  try {
    await baseOkbApi.createReview({
      subject_type: 'family',
      subject_id: row.family_type,
      assigned_reviewer: familyReviewActor.value,
      actor: familyReviewActor.value,
      idempotency_key: `family:${row.family_type}:create`,
    })
    await loadFamilies()
  } catch (error) {
    familyReviewError.value = error instanceof Error ? error.message : String(error)
  }
}

async function transitionFamilyReview(row: BaseOkbFamily, eventType: 'started' | 'approved' | 'rejected' | 'blocked' | 'skipped' | 'reopened') {
  if (!row.review_task) {
    familyReviewError.value = '请先创建审核任务。'
    return
  }
  familyReviewError.value = ''
  const draft = familyReviewDrafts.value.get(row.family_type) ?? { rationale: '', evidence: '' }
  if (['rejected', 'blocked', 'reopened'].includes(eventType) && !draft.rationale.trim()) {
    familyReviewError.value = '驳回、阻断和重开必须填写审核意见。'
    return
  }
  try {
    await baseOkbApi.transitionReview({
      subject_type: 'family',
      subject_id: row.family_type,
      actor: familyReviewActor.value || row.review_task.assigned_reviewer,
      event_type: eventType,
      expected_lock_version: row.review_task.lock_version,
      idempotency_key: `family:${row.family_type}:${eventType}:${row.review_task.lock_version}`,
      rationale: draft.rationale.trim() || eventType,
      evidence_refs: draft.evidence.trim(),
    })
    await loadFamilies()
    familyReviewDrafts.value.set(row.family_type, { rationale: '', evidence: '' })
    await loadReviewEvents(row)
  } catch (error) {
    familyReviewError.value = error instanceof Error ? error.message : String(error)
  }
}

function openFamilyReview(row: BaseOkbFamily) {
  familyReviewEventsKey.value = row.family_type
  familyReviewEvents.value = []
  void loadReviewEvents(row)
}

function familyReviewDraft(row: BaseOkbFamily) {
  return familyReviewDrafts.value.get(row.family_type) ?? { rationale: '', evidence: '' }
}

function updateFamilyReviewDraft(row: BaseOkbFamily, field: 'rationale' | 'evidence', value: string) {
  familyReviewDrafts.value.set(row.family_type, { ...familyReviewDraft(row), [field]: value })
}

async function loadScenarios() {
  scenarioLoading.value = true
  scenarioError.value = ''
  try {
    const result = await baseOkbApi.scenarios({ ...scenarioFilters.value, ...scenarioPage.value })
    scenarios.value = result
    if (!selectedScenario.value && result.rows.length) selectedScenarioId.value = result.rows[0].scenario_id
  } catch (error) {
    scenarioError.value = error instanceof Error ? error.message : String(error)
  } finally {
    scenarioLoading.value = false
  }
}

function ensureScenarioChart() {
  if (!scenarioGraphEl.value) return null
  const container = scenarioGraphEl.value
  if (!scenarioChart || scenarioChart.isDisposed() || scenarioChart.getDom() !== container) {
    scenarioChart?.dispose()
    scenarioChart = echarts.init(container)
  }
  return scenarioChart
}

function renderScenarioGraph() {
  const detail = selectedScenario.value
  if (!detail || detail.trigger_chains.length === 0) return
  void nextTick().then(() => {
    const chart = ensureScenarioChart()
    if (!chart) return
    setScenarioChartOption(chart, detail)
  })
}

function showRulesForType(l2Type: string) {
  ruleFilters.value.q = ''
  ruleFilters.value.l2_type = l2Type
  rulePage.value.offset = 0
  emit('navigate', 'baseokb:rules')
}

function showFamiliesForL2Type(l2Type: string) {
  familyFilters.value.q = ''
  familyFilters.value.l2_type = l2Type
  familyFilters.value.domain = ''
  familyFilters.value.review_status = ''
  familyFilters.value.confidence = ''
  familyPage.value.offset = 0
  emit('navigate', 'baseokb:families')
}

function showScenario(scenarioId: string) {
  scenarioFilters.value.q = scenarioId
  scenarioPage.value.offset = 0
  selectedScenarioId.value = scenarioId
  emit('navigate', 'baseokb:scenarios')
}

function showRelation(relationId: string) {
  relationFilters.value.q = relationId
  relationFilters.value.relation_type = ''
  relationFilters.value.propagation_kind = ''
  relationPage.value.offset = 0
  emit('navigate', 'baseokb:relations')
}

function setScenarioChartOption(chart: echarts.ECharts, detail: BaseOkbScenario) {
  const nodes = detail.trigger_chains.flatMap(chain => chain.types.map((type, index) => {
    const terminal = index === chain.types.length - 1
    return {
      id: type,
      name: chain.type_names[index],
      l2_type: type,
      terminal,
      symbolSize: terminal ? 34 : 28,
      itemStyle: { color: terminal ? '#38a078' : '#2f6fa8' },
    }
  }))
  const uniqueNodes = Array.from(new Map(nodes.map(node => [node.id, node])).values())
  const edges = detail.trigger_chains.flatMap(chain => chain.relations.map(relation => ({
    source: relation.from_type,
    target: relation.to_type,
    relation_id: relation.relation_id,
    conditions: relation.conditions.join(', '),
    lineStyle: { color: '#52708f', width: 2, curveness: 0.12 },
    symbol: ['none', 'arrow'],
  })))
  chart.setOption({
    tooltip: {
      formatter: (params: { dataType: string; data: Record<string, unknown> }) => {
        const data = params.data
        if (params.dataType === 'edge') {
          return `<b>${data.source} → ${data.target}</b><br/>关系：${data.relation_id}<br/>条件：${data.conditions || '无'}`
        }
        return `<b>${data.name}</b><br/>${data.l2_type}<br/>点击节点查看该 L2 类型的规则 lineage`
      },
    },
    series: [{
      type: 'graph', layout: 'force', roam: true, draggable: true,
      force: { repulsion: 420, edgeLength: [90, 180], gravity: 0.08 },
      label: { show: true, position: 'right', fontSize: 11, formatter: (params: { data: { name: string } }) => params.data.name },
      data: uniqueNodes,
      edges,
      emphasis: { focus: 'adjacency' },
    }],
  }, true)

  chart.off('click')
  chart.on('click', (params: echarts.ECElementEvent) => {
    const data = params.data as { l2_type?: string } | null
    if (params.dataType !== 'node' || !data?.l2_type) return
    showRulesForType(data.l2_type)
  })
}

function renderLayerGraph() {
  const chart = layerGraphEl.value
  if (!chart) return
  if (!layerChart || layerChart.isDisposed()) layerChart = echarts.init(chart)
  const nodes = [
    { id: 'rule', name: '原始告警规则', layer: '具体监控策略', symbolSize: 30, x: 80, y: 240, itemStyle: { color: '#7a94ad' } },
    { id: 'candidate', name: 'candidate', layer: '候选故障入口', symbolSize: 34, x: 320, y: 240, itemStyle: { color: '#2f6fa8' } },
    { id: 'family', name: 'family', layer: '审核分组', symbolSize: 30, x: 320, y: 430, itemStyle: { color: '#d79b35' } },
    { id: 'l2', name: 'infra L2', layer: '故障本体', symbolSize: 40, x: 590, y: 240, itemStyle: { color: '#38a078' } },
    { id: 'scenario', name: '场景', layer: '场景切片', symbolSize: 32, x: 820, y: 140, itemStyle: { color: '#6e7cc3' } },
    { id: 'relation', name: 'trigger 传播', layer: '多跳传播关系', symbolSize: 32, x: 820, y: 350, itemStyle: { color: '#6e7cc3' } },
  ]
  const edges = [
    { source: 'rule', target: 'candidate', label: '规则指向候选入口' },
    { source: 'candidate', target: 'family', label: '归入审核分组', lineStyle: { type: 'dashed', curveness: 0.12 } },
    { source: 'candidate', target: 'l2', label: '映射为故障本体' },
    { source: 'l2', target: 'scenario', label: '组成场景' },
    { source: 'l2', target: 'relation', label: '参与传播' },
  ]
  layerChart.setOption({
    tooltip: {
      formatter: (params: { dataType: string; data: Record<string, unknown> }) => {
        const data = params.data
        if (params.dataType === 'edge') return `<b>${data.source} → ${data.target}</b><br/>${data.label}`
        return `<b>${data.name}</b><br/>${data.layer}`
      },
    },
    series: [{
      type: 'graph', layout: 'none', roam: true, draggable: true,
      label: { show: true, position: 'bottom', fontSize: 11 },
      edgeLabel: { show: true, fontSize: 10, color: '#65738a', formatter: (params: { data: { label: string } }) => params.data.label },
      data: nodes,
      edges: edges.map(edge => ({ ...edge, symbol: ['none', 'arrow'], lineStyle: { color: '#52708f', width: 2, ...(edge.lineStyle ?? {}) } })),
      emphasis: { focus: 'adjacency' },
    }],
  })
}

watch(selectedScenarioId, async () => {
  await nextTick()
  renderScenarioGraph()
})

onBeforeUnmount(() => {
  scenarioChart?.dispose()
  scenarioChart = null
  proposalChart?.dispose()
  proposalChart = null
  layerChart?.dispose()
  layerChart = null
})

function handleWindowResize() {
  proposalChart?.resize()
  scenarioChart?.resize()
  layerChart?.resize()
}

onMounted(() => window.addEventListener('resize', handleWindowResize))
onBeforeUnmount(() => window.removeEventListener('resize', handleWindowResize))

async function loadRelations() {
  relationLoading.value = true
  relationError.value = ''
  try {
    const result = await baseOkbApi.relations({ ...relationFilters.value, ...relationPage.value })
    relationRows.value = result.rows
    relationTotal.value = result.total
  } catch (error) {
    relationError.value = error instanceof Error ? error.message : String(error)
  } finally {
    relationLoading.value = false
  }
}

const titles: Record<string, { title: string; desc: string }> = {
  'baseokb:overview': { title: 'BaseOKB 总览', desc: '当前 L2 结构基线的规模、权威源与证据状态。' },
  'baseokb:types': { title: '告警类型', desc: '按 L2 类型查看 candidate、规则数、来源域与事故支持状态。' },
  'baseokb:rules': { title: '告警规则', desc: '从原始告警规则到 candidate、family 与 L2 类型的 lineage。' },
  'baseokb:families': { title: 'Family 审核', desc: '按人工审核分组查看 candidate、规则、置信度与审核状态；family 不参与传播。' },
  'baseokb:scenario-proposals': { title: '场景提案', desc: '人工创建、编辑和提交故障场景提案；提案不直接修改权威结构。' },
  'baseokb:scenarios': { title: '故障场景', desc: '按场景查看 trigger 主链与关系引用。' },
  'baseokb:relations': { title: '传播关系', desc: '查看 trigger / risk / indicate 与跨域语义裁决。' },
}

const current = computed(() => titles[props.page] ?? { title: 'BaseOKB', desc: '' })

watch([proposalGraphNodes, proposalGraphEdges, () => props.page], () => {
  void nextTick().then(renderProposalGraph)
})

watch(() => props.page, () => {
  if (props.page === 'baseokb:overview') void loadManagementOverview()
  if (props.page === 'baseokb:types') void loadTypes()
  if (props.page === 'baseokb:rules') void loadRules()
  if (props.page === 'baseokb:families') void loadFamilies()
  if (props.page === 'baseokb:scenario-proposals') {
    void loadReviewers()
    void loadScenarioProposals()
    void loadLlmStatus()
    void loadProposalContext()
  }
  if (props.page === 'baseokb:scenarios') void loadScenarios()
  if (props.page === 'baseokb:relations') void loadRelations()
})

onMounted(() => {
  if (props.page === 'baseokb:types') void loadTypes()
  if (props.page === 'baseokb:rules') void loadRules()
  if (props.page === 'baseokb:families') void loadFamilies()
  if (props.page === 'baseokb:scenario-proposals') {
    void loadReviewers()
    void loadScenarioProposals()
    void loadLlmStatus()
    void loadProposalContext()
  }
  if (props.page === 'baseokb:scenarios') void loadScenarios()
  if (props.page === 'baseokb:relations') void loadRelations()
})

onMounted(async () => {
  if (props.page === 'baseokb:overview') {
    await nextTick()
    renderLayerGraph()
  }
  if (props.page !== 'baseokb:scenarios') return
  await nextTick()
  renderScenarioGraph()
})

watch(() => props.page, async value => {
  if (value !== 'baseokb:overview') return
  await nextTick()
  renderLayerGraph()
})
</script>

<template>
  <div class="baseokb-console">
    <section class="panel">
      <div class="panel-title">
        <div>
          <h2>{{ current.title }}</h2>
          <span class="muted">{{ current.desc }}</span>
        </div>
        <el-button v-if="page === 'baseokb:overview'" :icon="Refresh" :loading="overviewLoading" @click="loadOverview">刷新</el-button>
        <el-tag v-if="overview" type="warning" effect="plain">l2_draft_v0.1 · 专家假设 · 零事故证据</el-tag>
      </div>
      <el-alert v-if="overviewError" type="error" :title="overviewError" :closable="false" show-icon class="spaced" />

      <template v-if="page === 'baseokb:overview'">
        <div v-if="overview" class="baseokb-metrics">
          <article><span>L2 类型</span><strong>{{ overview.types }}</strong><small>含 2 个观测标注类型</small></article>
          <article><span>规则 lineage</span><strong>{{ overview.rules }}</strong><small>告警规则全量投影</small></article>
          <article><span>故障场景</span><strong>{{ overview.scenarios }}</strong><small>trigger 主链切片</small></article>
          <article><span>共享关系</span><strong>{{ overview.relations }}</strong><small>{{ overview.trigger_relations }} 条 trigger 参与传播</small></article>
          <article><span>对象跨域</span><strong>{{ overview.object_cross_domain }}</strong><small>另有 5 条实例待判</small></article>
          <article><span>证据状态</span><strong>0</strong><small>真实事故支持</small></article>
        </div>
        <section class="baseokb-management">
          <div>
            <h3>审核进度</h3>
            <div v-if="reviewStatistics" class="baseokb-review-progress">
              <span v-for="state in ['unreviewed', 'pending', 'in_review', 'approved', 'rejected', 'blocked', 'skipped']" :key="state">
                {{ state }}：{{ reviewStatistics[state as keyof BaseOkbReviewStatistics] }}
              </span>
            </div>
            <p v-else class="muted">暂无审核统计。</p>
          </div>
          <div>
            <h3>导入快照</h3>
            <el-table v-if="importSnapshots.length" :data="importSnapshots" size="small" class="task-table">
              <el-table-column prop="snapshot_id" label="Snapshot" min-width="220" show-overflow-tooltip />
              <el-table-column prop="model_version" label="模型版本" width="130" />
              <el-table-column prop="status" label="状态" width="100" />
              <el-table-column prop="importer_version" label="导入器" width="150" />
              <el-table-column prop="imported_at" label="导入时间" min-width="160" />
            </el-table>
            <p v-else class="muted">暂无导入历史。</p>
          </div>
          <div>
            <h3>确定性导出</h3>
            <p class="muted">从 MySQL 当前结构数据和审核事件状态生成 l2-types / families / relations CSV，并记录 SHA-256 与 review_event_head。</p>
            <el-button type="primary" :loading="exportLoading" @click="runExport">生成导出</el-button>
            <div v-if="exportManifest" class="baseokb-export-result">
              <p>export_id：{{ exportManifest.export_id }}<br />review_event_head：{{ exportManifest.review_event_head }}<br />manifest：{{ exportManifest.manifest_sha256 }}</p>
              <div>
                <a v-for="file in exportManifest.files" :key="file.name" :href="exportDownloadUrl(file.name)" download>{{ file.name }}（{{ file.row_count }} 行）</a>
                <a :href="exportDownloadUrl('manifest.json')" download>manifest.json</a>
              </div>
            </div>
            <el-alert v-if="exportError" type="error" :title="exportError" :closable="false" show-icon class="spaced" />
          </div>
        </section>
        <div class="baseokb-layer-block">
          <h3>BaseOKB 的层级关系</h3>
          <div ref="layerGraphEl" class="baseokb-layer-graph" />
          <p class="muted">原始告警规则是监控系统的具体策略；candidate 是规则指向的候选故障入口；family 是人工审核分组；infra L2 是跨系统仍成立的故障本体；场景和 trigger 传播只建立在 L2 上。family 不参与传播。</p>
          <el-table :data="[
            { layer: '原始告警规则', example: 'netops:20 / cloudbee:1786 / dci:1781', question: '哪条监控策略触发告警', final: '否', propagation: '否' },
            { layer: 'candidate', example: 'net.port.crc_error / server.gpu.hw.fault', question: '规则指向哪个候选故障入口', final: '否', propagation: '否' },
            { layer: 'family', example: 'fam.net.port.link_quality', question: '审核时归为哪组规则', final: '否', propagation: '否' },
            { layer: 'infra L2', example: 'infra.network.link_quality_degrade', question: '换系统后仍成立的故障本体是什么', final: '是', propagation: '是' },
          ]" size="small" class="task-table">
            <el-table-column prop="layer" label="层" min-width="130" />
            <el-table-column prop="example" label="示例" min-width="280" />
            <el-table-column prop="question" label="回答的问题" min-width="220" />
            <el-table-column prop="final" label="最终本体" width="90" />
            <el-table-column prop="propagation" label="参与传播" width="90" />
          </el-table>
        </div>
        <el-descriptions v-if="overview" title="权威源" :column="1" border class="spaced">
          <el-descriptions-item v-for="source in overview.authority" :key="source" :label="source">{{ source }}</el-descriptions-item>
        </el-descriptions>
      </template>

      <template v-else-if="page === 'baseokb:types'">
        <div class="filters">
          <el-input v-model="typeFilters.q" placeholder="搜索 L2 / 名称" clearable @keyup.enter="typePage.offset = 0; loadTypes()" />
          <el-select v-model="typeFilters.domain" clearable placeholder="全部来源域" @change="typePage.offset = 0; loadTypes()">
            <el-option label="server" value="server" />
            <el-option label="network" value="network" />
            <el-option label="dci" value="dci" />
          </el-select>
          <el-button type="primary" :icon="Refresh" :loading="typeLoading" @click="typePage.offset = 0; loadTypes()">刷新</el-button>
        </div>
        <el-alert v-if="typeError" type="error" :title="typeError" :closable="false" show-icon class="spaced" />
        <el-table v-loading="typeLoading" :data="typeRows" row-key="l2_type" class="task-table">
          <el-table-column prop="l2_type" label="L2 类型" min-width="240" show-overflow-tooltip />
          <el-table-column prop="l2_name" label="名称" min-width="150" />
          <el-table-column prop="domains" label="来源域" min-width="110" />
          <el-table-column prop="candidate_count" label="candidate" width="100" />
          <el-table-column prop="rule_count" label="规则" width="80" />
          <el-table-column prop="enabled_count" label="启用" width="80" />
          <el-table-column prop="incident_support_count" label="事故支持" width="90" />
          <el-table-column label="操作" width="280" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="showRulesForType(row.l2_type)">看规则</el-button>
            </template>
          </el-table-column>
          <template #empty><el-empty description="暂无类型" :image-size="60" /></template>
        </el-table>
        <div class="pagination">
          <span class="muted">{{ typeTotal }} 条 · 第 {{ Math.floor(typePage.offset / typePage.limit) + 1 }} 页</span>
          <span>
            <el-button :disabled="typePage.offset === 0 || typeLoading" @click="typePage.offset -= typePage.limit; loadTypes()">上一页</el-button>
            <el-button :disabled="typePage.offset + typePage.limit >= typeTotal || typeLoading" @click="typePage.offset += typePage.limit; loadTypes()">下一页</el-button>
          </span>
        </div>
      </template>

      <template v-else-if="page === 'baseokb:rules'">
        <div class="filters">
          <el-input v-model="ruleFilters.q" placeholder="搜索规则 / record_uid / candidate / family" clearable @keyup.enter="rulePage.offset = 0; loadRules()" />
          <el-select v-model="ruleFilters.domain" clearable placeholder="全部来源域" @change="rulePage.offset = 0; loadRules()">
            <el-option label="server" value="server" />
            <el-option label="network" value="network" />
            <el-option label="dci" value="dci" />
          </el-select>
          <el-input v-model="ruleFilters.l2_type" placeholder="按 L2 类型过滤" clearable @keyup.enter="rulePage.offset = 0; loadRules()" />
          <el-select v-model="ruleFilters.enabled" clearable placeholder="全部状态" @change="rulePage.offset = 0; loadRules()">
            <el-option label="启用" value="true" />
            <el-option label="停用" value="false" />
          </el-select>
          <el-button type="primary" :icon="Refresh" :loading="ruleLoading" @click="rulePage.offset = 0; loadRules()">刷新</el-button>
        </div>
        <el-alert v-if="ruleError" type="error" :title="ruleError" :closable="false" show-icon class="spaced" />
        <el-table v-loading="ruleLoading" :data="ruleRows" row-key="record_uid" class="task-table">
          <el-table-column prop="rule_name" label="规则名称" min-width="220" show-overflow-tooltip />
          <el-table-column prop="record_uid" label="record_uid" min-width="130" />
          <el-table-column prop="domain" label="域" width="90" />
          <el-table-column label="启用" width="80"><template #default="{ row }">{{ row.enabled ? '启用' : '停用' }}</template></el-table-column>
          <el-table-column prop="candidate_fault_type" label="candidate" min-width="190" show-overflow-tooltip />
          <el-table-column prop="family_type" label="family" min-width="200" show-overflow-tooltip />
          <el-table-column prop="l2_type" label="L2" min-width="230" show-overflow-tooltip />
          <el-table-column type="expand">
            <template #default="{ row }">
              <div class="baseokb-rule-detail">
                <p><b>source_rule_id：</b>{{ row.source_rule_id }}</p>
                <p><b>channel：</b>{{ row.channel }}</p>
                <p><b>semantic_role：</b>{{ row.semantic_role }}</p>
                <p><b>evidence_basis：</b>{{ row.evidence_basis }} · incident_support={{ row.incident_support_count }}</p>
                <p><b>场景：</b>{{ row.scenario_ids.join(' | ') || '—' }}</p>
                <p><b>关系：</b>{{ row.relation_ids.join(' | ') || '—' }}</p>
                <p><b>条件：</b>{{ row.relation_conditions.join(' | ') || '—' }}</p>
                <p><b>raw_ref：</b>{{ row.raw_ref }}</p>
                <div class="baseokb-rule-actions">
                  <el-button link type="primary" @click="showFamiliesForL2Type(row.l2_type)">查看 L2 Family</el-button>
                  <el-button v-for="scenarioId in row.scenario_ids" :key="scenarioId" link type="primary" @click="showScenario(scenarioId)">场景 {{ scenarioId }}</el-button>
                  <el-button v-for="relationId in row.relation_ids" :key="relationId" link type="primary" @click="showRelation(relationId)">关系 {{ relationId }}</el-button>
                </div>
              </div>
            </template>
          </el-table-column>
          <template #empty><el-empty description="暂无规则" :image-size="60" /></template>
        </el-table>
        <div class="pagination">
          <span class="muted">{{ ruleTotal }} 条 · 第 {{ Math.floor(rulePage.offset / rulePage.limit) + 1 }} 页</span>
          <span>
            <el-button :disabled="rulePage.offset === 0 || ruleLoading" @click="rulePage.offset -= rulePage.limit; loadRules()">上一页</el-button>
            <el-button :disabled="rulePage.offset + rulePage.limit >= ruleTotal || ruleLoading" @click="rulePage.offset += rulePage.limit; loadRules()">下一页</el-button>
          </span>
        </div>
      </template>

      <template v-else-if="page === 'baseokb:families'">
        <div class="filters">
          <el-input v-model="familyFilters.q" placeholder="搜索 family / candidate / 描述 / 判别条件" clearable @keyup.enter="familyPage.offset = 0; loadFamilies()" />
          <el-input v-model="familyFilters.l2_type" placeholder="按 L2 类型过滤" clearable @keyup.enter="familyPage.offset = 0; loadFamilies()" />
          <el-select v-model="familyFilters.domain" clearable placeholder="全部来源域" @change="familyPage.offset = 0; loadFamilies()">
            <el-option label="server" value="server" />
            <el-option label="network" value="network" />
            <el-option label="dci" value="dci" />
          </el-select>
          <el-select v-model="familyFilters.review_status" clearable placeholder="全部审核状态" @change="familyPage.offset = 0; loadFamilies()">
            <el-option label="active" value="active" />
            <el-option label="pending" value="pending" />
            <el-option label="inactive" value="inactive" />
            <el-option label="blocked" value="blocked" />
          </el-select>
          <el-select v-model="familyFilters.confidence" clearable placeholder="全部置信度" @change="familyPage.offset = 0; loadFamilies()">
            <el-option label="high" value="high" />
            <el-option label="medium" value="medium" />
            <el-option label="low" value="low" />
          </el-select>
          <el-button type="primary" :icon="Refresh" :loading="familyLoading" @click="familyPage.offset = 0; loadFamilies()">刷新</el-button>
          <el-select v-model="familyReviewActor" placeholder="审核人" class="baseokb-reviewer">
            <el-option v-for="reviewer in familyReviewers" :key="reviewer" :label="reviewer" :value="reviewer" />
          </el-select>
          <el-select v-model="familySort" class="baseokb-sort">
            <el-option label="按审核顺序" value="review_order" />
            <el-option label="按规则数" value="rule_count" />
            <el-option label="按启用数" value="enabled_count" />
          </el-select>
        </div>
        <el-alert v-if="familyError" type="error" :title="familyError" :closable="false" show-icon class="spaced" />
        <el-alert v-if="familyReviewError" type="error" :title="familyReviewError" :closable="false" show-icon class="spaced" />
        <el-table v-loading="familyLoading" :data="familyRows" row-key="family_type" class="task-table">
          <el-table-column prop="review_order" label="顺序" width="70" sortable />
          <el-table-column prop="family_type" label="Family" min-width="230" show-overflow-tooltip />
          <el-table-column prop="family_name" label="名称" min-width="160" />
          <el-table-column prop="domain" label="域" width="90" />
          <el-table-column label="审核状态" width="100"><template #default="{ row }"><el-tag :type="row.review_status === 'active' ? 'success' : row.review_status === 'pending' ? 'warning' : 'info'" size="small">{{ row.review_status }}</el-tag></template></el-table-column>
          <el-table-column label="流程状态" width="110"><template #default="{ row }"><el-tag :type="reviewState(row) === 'approved' ? 'success' : reviewState(row) === 'in_review' ? 'warning' : reviewState(row) === 'unreviewed' ? 'info' : 'danger'" size="small">{{ reviewState(row) }}</el-tag></template></el-table-column>
          <el-table-column prop="confidence" label="置信度" width="90" />
          <el-table-column prop="rule_count" label="规则" width="80" sortable />
          <el-table-column prop="enabled_count" label="启用" width="80" sortable />
          <el-table-column label="candidate" min-width="260"><template #default="{ row }"><div class="mono">{{ row.candidate_types.join(' | ') }}</div></template></el-table-column>
          <el-table-column label="操作" width="430" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="ruleFilters.q = row.family_type; ruleFilters.l2_type = ''; rulePage.offset = 0; emit('navigate', 'baseokb:rules')">看规则</el-button>
              <el-button v-if="!row.review_task" link type="primary" @click="createFamilyReview(row)">创建审核</el-button>
              <template v-else>
                <el-button v-if="row.review_task.state === 'pending'" link type="primary" @click="transitionFamilyReview(row, 'started')">开始</el-button>
                <el-button v-if="row.review_task.state === 'in_review'" link type="success" @click="transitionFamilyReview(row, 'approved')">通过</el-button>
                <el-button v-if="row.review_task.state === 'in_review'" link type="danger" @click="transitionFamilyReview(row, 'rejected')">驳回</el-button>
                <el-button v-if="row.review_task.state === 'in_review'" link type="warning" @click="transitionFamilyReview(row, 'blocked')">阻断</el-button>
                <el-button v-if="row.review_task.state === 'in_review'" link type="info" @click="transitionFamilyReview(row, 'skipped')">跳过</el-button>
                <el-button v-if="['rejected', 'blocked', 'skipped', 'approved'].includes(row.review_task.state)" link type="primary" @click="transitionFamilyReview(row, 'reopened')">{{ row.review_task.state === 'approved' ? '重审' : '重开' }}</el-button>
              </template>
            </template>
          </el-table-column>
          <el-table-column type="expand">
            <template #default="{ row }">
              <div class="baseokb-family-detail">
                <p><b>故障描述：</b>{{ row.fault_description }}</p>
                <p><b>判别条件：</b>{{ row.discriminator }}</p>
                <p><b>示例规则：</b>{{ row.example_rules.join(' | ') }}</p>
                <p class="muted">review_status 是结构基线状态；流程状态来自 MySQL 审核事件，审核通过不改变知识结构。</p>
                <div class="baseokb-review-inputs">
                  <el-input :model-value="familyReviewDraft(row).rationale" placeholder="审核意见（驳回 / 阻断 / 重开必填）" clearable @update:model-value="(value: string | number) => updateFamilyReviewDraft(row, 'rationale', String(value))" />
                  <el-input :model-value="familyReviewDraft(row).evidence" placeholder="证据或说明，选填" clearable @update:model-value="(value: string | number) => updateFamilyReviewDraft(row, 'evidence', String(value))" />
                  <el-button @click="openFamilyReview(row)">查看时间线</el-button>
                </div>
                <div v-if="familyReviewEventsKey === row.family_type && familyReviewEvents.length" class="baseokb-review-events">
                  <div v-for="event in familyReviewEvents" :key="event.review_event_id" class="baseokb-review-event">
                    <b>{{ event.event_type }}</b><span>{{ event.actor }}</span><span>{{ event.created_at }}</span>
                    <p>{{ event.rationale }}</p>
                    <small v-if="event.evidence_refs">证据：{{ event.evidence_refs }}</small>
                  </div>
                </div>
              </div>
            </template>
          </el-table-column>
          <template #empty><el-empty description="暂无 Family" :image-size="60" /></template>
        </el-table>
        <div class="pagination">
          <span class="muted">{{ familyTotal }} 条 · 第 {{ Math.floor(familyPage.offset / familyPage.limit) + 1 }} 页</span>
          <span>
            <el-button :disabled="familyPage.offset === 0 || familyLoading" @click="familyPage.offset -= familyPage.limit; loadFamilies()">上一页</el-button>
            <el-button :disabled="familyPage.offset + familyPage.limit >= familyTotal || familyLoading" @click="familyPage.offset += familyPage.limit; loadFamilies()">下一页</el-button>
          </span>
        </div>
      </template>

      <template v-else-if="page === 'baseokb:scenario-proposals'">
        <div class="baseokb-proposal-layout">
          <aside class="baseokb-proposal-side">
            <h3>助手</h3>
            <div class="filters">
              <el-select v-model="proposalActor" placeholder="创建人">
                <el-option v-for="reviewer in familyReviewers" :key="`actor-${reviewer}`" :label="reviewer" :value="reviewer" />
              </el-select>
              <el-select v-model="proposalAssignedReviewer" placeholder="审核人">
                <el-option v-for="reviewer in familyReviewers" :key="`reviewer-${reviewer}`" :label="reviewer" :value="reviewer" />
              </el-select>
              <el-button @click="resetProposalForm">新建提案</el-button>
            </div>
            <el-alert
              v-if="proposalValidation.status"
              :type="proposalValidation.status === 'pass' ? 'success' : proposalValidation.status === 'warning' ? 'warning' : 'error'"
              :title="`校验状态：${proposalValidation.status}`"
              :closable="false"
              show-icon
            >
              <div v-if="proposalValidation.errors.length || proposalValidation.warnings.length">
                <p v-for="message in proposalValidation.errors" :key="`error-${message}`">{{ message }}</p>
                <p v-for="message in proposalValidation.warnings" :key="`warning-${message}`">{{ message }}</p>
              </div>
            </el-alert>
            <el-alert v-if="proposalError" type="error" :title="proposalError" :closable="false" show-icon />
            <el-alert v-if="mergedSnapshotId" type="success" :title="`已生成新 snapshot：${mergedSnapshotId}`" :closable="false" show-icon />
            <div class="baseokb-llm-panel">
              <div class="baseokb-llm-panel-head">
                <div>
                  <h4>AI 对话</h4>
                  <span class="muted">默认显示摘要，点击“原始数据”查看发送给模型的上下文和模型返回。</span>
                </div>
                <el-button size="small" @click="proposalHistoryVisible = !proposalHistoryVisible">
                  {{ proposalHistoryVisible ? '收起原始数据' : '原始数据' }}
                </el-button>
              </div>
              <div v-if="proposalMessages.length" class="baseokb-llm-messages">
                <div
                  v-for="(message, index) in proposalMessages"
                  :key="`${message.generation_id ?? 'local'}-${index}`"
                  :class="`baseokb-llm-message ${message.role}`"
                >
                  <div class="baseokb-llm-message-meta">
                    <span>{{ message.role === 'user' ? '用户' : message.role === 'assistant' ? 'AI' : '系统' }}</span>
                    <span v-if="message.model">{{ message.model }}</span>
                    <span v-if="message.usage?.total_tokens">tokens {{ message.usage.total_tokens }}</span>
                  </div>
                  <div>{{ message.content }}</div>
                </div>
              </div>
              <el-collapse v-if="proposalHistoryVisible" class="baseokb-llm-history">
                <el-collapse-item
                  v-for="message in proposalMessages.filter(item => item.generation_id)"
                  :key="`history-${message.generation_id}-${message.role}`"
                  :title="`#${message.generation_id} ${message.role === 'user' ? '发送数据' : '模型返回'}`"
                >
                  <pre>{{ message.role === 'user' ? proposalLlmRequest(message.generation_id!) : proposalLlmResponse(message.generation_id!) }}</pre>
                </el-collapse-item>
              </el-collapse>
              <el-input v-model="proposalRequest" type="textarea" :rows="3" placeholder="继续描述或调整场景，例如：把范围限定到机柜双路掉电，服务器 CRC 独立处理" />
              <div>
                <el-button :disabled="!llmStatus?.available" :loading="llmGenerating" @click="generateProposal">AI 生成草稿</el-button>
                <span class="muted">{{ llmStatus?.available ? `模型 ${llmStatus.model} · ${llmStatus.prompt_version}` : '模型未配置，可手工创建提案' }}</span>
              </div>
            </div>
            <div class="baseokb-proposal-list">
              <h3>提案列表</h3>
              <div class="filters">
                <el-select v-model="proposalFilter" clearable placeholder="全部状态" @change="loadScenarioProposals">
                  <el-option label="draft" value="draft" />
                  <el-option label="in_review" value="in_review" />
                  <el-option label="approved" value="approved" />
                  <el-option label="rejected" value="rejected" />
                  <el-option label="merged" value="merged" />
                </el-select>
                <el-button :icon="Refresh" :loading="proposalLoading" @click="loadScenarioProposals">刷新</el-button>
              </div>
              <el-table v-loading="proposalLoading" :data="proposalRows" size="small" class="task-table">
                <el-table-column prop="proposal_id" label="ID" width="55" />
                <el-table-column prop="scenario_id" label="Scenario" min-width="160" show-overflow-tooltip />
                <el-table-column prop="status" label="状态" width="85" />
                <el-table-column prop="validation_status" label="校验" width="75" />
                <el-table-column label="操作" width="70">
                  <template #default="{ row }">
                    <el-button link type="primary" :disabled="row.status !== 'draft'" @click="editProposal(row)">编辑</el-button>
                  </template>
                </el-table-column>
                <template #empty><el-empty description="暂无场景提案" :image-size="50" /></template>
              </el-table>
            </div>
          </aside>
          <section class="baseokb-proposal-main">
            <div class="baseokb-proposal-head">
              <div>
                <h3>提案工作区</h3>
                <p class="muted">提案是结构变更草稿；审核通过并合并后才生成新 snapshot，不直接修改权威结构。</p>
              </div>
              <el-button @click="resetProposalForm">新建提案</el-button>
            </div>
            <div class="baseokb-proposal-form">
              <el-select v-model="proposalForm.base_scenario_id" clearable filterable placeholder="基于现有场景（留空表示新建）">
                <el-option v-for="scenario in proposalScenarioOptions" :key="scenario.scenario_id" :label="proposalScenarioLabel(scenario)" :value="scenario.scenario_id" />
              </el-select>
              <el-input v-model="proposalForm.name" placeholder="场景名称" />
              <el-input v-model="proposalForm.description" type="textarea" :rows="4" placeholder="场景描述、边界和证据要求" />
              <el-select v-model="proposalForm.involved_types" multiple filterable placeholder="选择涉及类型">
                <el-option v-for="type in proposalTypeOptions" :key="type.l2_type" :label="proposalTypeLabel(type)" :value="type.l2_type" />
              </el-select>
              <el-select v-model="proposalForm.relation_ids" multiple filterable placeholder="选择传播关系">
                <el-option v-for="relation in proposalRelationOptions" :key="relation.relation_id" :label="proposalRelationLabel(relation)" :value="relation.relation_id" />
              </el-select>
              <div v-if="proposalGraphReady" class="baseokb-proposal-graph-wrap">
                <div ref="proposalGraphEl" class="baseokb-proposal-graph" />
                <div class="muted">知识拓扑：实线为 trigger，虚线为 risk / indicate；图不表示实际资产连接。</div>
              </div>
              <div v-if="proposalForm.involved_types.length || proposalForm.relation_ids.length" class="baseokb-proposal-context">
                <div>
                  <b>使用类型</b>
                  <span v-for="type in proposalForm.involved_types" :key="type">{{ proposalTypeName(type) }}（{{ type }}）</span>
                </div>
                <div>
                  <b>使用关系</b>
                  <span v-for="relation in proposalForm.relation_ids" :key="relation">{{ proposalRelationDetail(relation) }} / {{ relation }}</span>
                </div>
              </div>
              <div>
                <el-button type="primary" :loading="proposalSaving" @click="saveProposalDraft">{{ proposalForm.proposal_id ? '保存修改' : '保存提案' }}</el-button>
                <el-button :disabled="!proposalForm.proposal_id || proposalValidation.status === 'fail'" :loading="proposalSaving" @click="submitProposalForReview">提交审核</el-button>
                <el-button :loading="proposalMerging" @click="mergeProposals">合并已通过提案</el-button>
              </div>
            </div>
          </section>
        </div>
      </template>

      <template v-else-if="page === 'baseokb:scenarios'">
        <div class="filters">
          <el-input v-model="scenarioFilters.q" placeholder="搜索场景 / 描述" clearable @keyup.enter="scenarioPage.offset = 0; loadScenarios()" />
          <el-button type="primary" :icon="Refresh" :loading="scenarioLoading" @click="scenarioPage.offset = 0; loadScenarios()">刷新</el-button>
        </div>
        <el-alert v-if="scenarioError" type="error" :title="scenarioError" :closable="false" show-icon class="spaced" />
        <div class="baseokb-scenario-layout">
          <el-table v-loading="scenarioLoading" :data="scenarios.rows" row-key="scenario_id" class="task-table" @row-click="selectedScenarioId = $event.scenario_id" highlight-current-row>
            <el-table-column prop="scenario_id" label="场景 ID" min-width="220" />
            <el-table-column prop="name" label="名称" min-width="150" />
            <el-table-column label="主链" width="80"><template #default="{ row }">{{ row.trigger_chains.length }}</template></el-table-column>
            <template #empty><el-empty description="暂无场景" :image-size="60" /></template>
          </el-table>
          <div class="baseokb-scenario-detail">
            <template v-if="selectedScenario">
              <h3>{{ selectedScenario.name }}</h3>
              <p class="muted">{{ selectedScenario.description }}</p>
              <div v-if="selectedScenario.trigger_chains.length > 0" class="baseokb-scenario-graph-wrap">
                <div ref="scenarioGraphEl" class="baseokb-scenario-graph" />
                <div class="muted">知识拓扑：节点为 L2 类型，连线为 trigger 关系；点击节点查看该类型规则 lineage。图不表示实际资产拓扑。</div>
              </div>
              <el-empty v-else description="该场景无 trigger 主链" :image-size="60" />
              <div v-for="(chain, chainIndex) in selectedScenario.trigger_chains" :key="chainIndex" class="baseokb-chain">
                <div class="baseokb-chain-types">
                  <span v-for="(type, index) in chain.types" :key="type" class="baseokb-chain-node">
                    {{ chain.type_names[index] }}
                    <small>{{ type }}</small>
                  </span>
                  <span v-if="chain.types.length === 1" class="baseokb-chain-node">单点场景</span>
                </div>
                <div v-for="relation in chain.relations" :key="relation.relation_id" class="baseokb-chain-edge">
                  <code>{{ relation.relation_id }}</code>
                  <span>{{ relation.from_type }} → {{ relation.to_type }}</span>
                  <small>条件：{{ relation.conditions.join(', ') || '无' }}</small>
                </div>
              </div>
            </template>
            <el-empty v-else description="请选择场景" :image-size="60" />
          </div>
        </div>
      </template>

      <template v-else-if="page === 'baseokb:relations'">
        <div class="filters">
          <el-input v-model="relationFilters.q" placeholder="搜索关系 / from / to" clearable @keyup.enter="relationPage.offset = 0; loadRelations()" />
          <el-select v-model="relationFilters.relation_type" clearable placeholder="全部关系" @change="relationPage.offset = 0; loadRelations()">
            <el-option label="trigger" value="trigger" />
            <el-option label="risk" value="risk" />
            <el-option label="indicate" value="indicate" />
          </el-select>
          <el-select v-model="relationFilters.propagation_kind" clearable placeholder="全部跨域语义" @change="relationPage.offset = 0; loadRelations()">
            <el-option label="对象域跨域" value="object_cross_domain" />
            <el-option label="实例待判" value="instance_dependent" />
            <el-option label="来源重叠" value="source_overlap" />
            <el-option label="观测标注" value="observation_annotation" />
          </el-select>
          <el-button type="primary" :icon="Refresh" :loading="relationLoading" @click="relationPage.offset = 0; loadRelations()">刷新</el-button>
        </div>
        <el-alert v-if="relationError" type="error" :title="relationError" :closable="false" show-icon class="spaced" />
        <el-table v-loading="relationLoading" :data="relationRows" row-key="relation_id" class="task-table">
          <el-table-column prop="relation_id" label="关系 ID" min-width="180" />
          <el-table-column label="传播" min-width="280"><template #default="{ row }"><div class="mono">{{ row.from_type }}</div><div class="mono">→ {{ row.to_type }}</div></template></el-table-column>
          <el-table-column prop="relation_type" label="类型" width="95" />
          <el-table-column label="条件" min-width="180"><template #default="{ row }">{{ row.conditions.join(', ') || '—' }}</template></el-table-column>
          <el-table-column label="跨域语义" min-width="140"><template #default="{ row }">{{ row.propagation_kind || '—' }}</template></el-table-column>
          <el-table-column prop="incident_support_count" label="事故支持" width="90" />
          <template #empty><el-empty description="暂无关系" :image-size="60" /></template>
        </el-table>
        <div class="pagination">
          <span class="muted">{{ relationTotal }} 条 · 第 {{ Math.floor(relationPage.offset / relationPage.limit) + 1 }} 页</span>
          <span>
            <el-button :disabled="relationPage.offset === 0 || relationLoading" @click="relationPage.offset -= relationPage.limit; loadRelations()">上一页</el-button>
            <el-button :disabled="relationPage.offset + relationPage.limit >= relationTotal || relationLoading" @click="relationPage.offset += relationPage.limit; loadRelations()">下一页</el-button>
          </span>
        </div>
      </template>

      <div class="baseokb-actions">
        <el-button v-if="page !== 'baseokb:overview'" link type="primary" @click="emit('navigate', 'baseokb:overview')">返回总览</el-button>
      </div>
    </section>
  </div>
</template>
