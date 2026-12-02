<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch, type PropType } from 'vue'
import { LOCAL_REVIEW_SESSION, okbApi, type RuleCondition } from '../api/okb'

const props = defineProps({
  edgeId: { type: String, required: true },
  token: { type: [String, Symbol] as PropType<string | typeof LOCAL_REVIEW_SESSION>, required: true },
})
const emit = defineEmits<{ changed: []; expired: [] }>()
const hasToken = computed(() => props.token === LOCAL_REVIEW_SESSION || (typeof props.token === 'string' && !!props.token.trim()))
type Detail = Awaited<ReturnType<typeof okbApi.edgeGovernance>>
type Proposal = Detail['proposals'][number]
const detail = ref<Detail>()
const conditionText = ref('[]'), timing = ref(''), reason = ref('')
const reviewReasons = ref<Record<string, string>>({})
const loading = ref(false), writing = ref(false), conflict = ref(false), error = ref('')
let generation = 0
onBeforeUnmount(() => { generation++ })

const pretty = (x: unknown) => JSON.stringify(x, null, 2)
function canonical(x: unknown): unknown {
  if (Array.isArray(x)) return x.map(canonical)
  if (x && typeof x === 'object') return Object.fromEntries(Object.entries(x).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => [k, canonical(v)]))
  return x
}
function isCondition(x: unknown): x is RuleCondition {
  return !!x && typeof x === 'object' && 'fact_key' in x && typeof x.fact_key === 'string' && !!x.fact_key.trim()
    && 'op' in x && typeof x.op === 'string' && !!x.op.trim() && 'value' in x
    && (!('label' in x) || typeof x.label === 'string')
}
const parsed = computed<RuleCondition[] | null>(() => {
  try {
    const value: unknown = JSON.parse(conditionText.value)
    return Array.isArray(value) && value.every(isCondition) ? value : null
  } catch { return null }
})
const conditionsChanged = computed(() => parsed.value !== null && pretty(canonical(parsed.value)) !== pretty(canonical(detail.value?.conditions ?? [])))
const timingChanged = computed(() => timing.value !== (detail.value?.time_constraints ?? ''))
const canSubmit = computed(() => detail.value && !writing.value && !conflict.value && parsed.value !== null && reason.value.trim() && (conditionsChanged.value || timingChanged.value))

function reset() {
  generation++
  detail.value = undefined
  conditionText.value = '[]'; timing.value = ''; reason.value = ''; reviewReasons.value = {}
  error.value = ''; conflict.value = false; writing.value = false; loading.value = false
}
function expireLocalSession(e: unknown) {
  if (props.token !== LOCAL_REVIEW_SESSION || !e || typeof e !== 'object' || !('status' in e) || (e.status !== 401 && e.status !== 403)) return false
  reset()
  emit('expired')
  return true
}
async function load() {
  reset()
  const ticket = generation
  if (!props.edgeId || !hasToken.value) return
  loading.value = true
  try {
    const view = await okbApi.edgeGovernance(props.edgeId, props.token)
    if (ticket !== generation) return
    detail.value = view
    conditionText.value = pretty(view.conditions ?? [])
    timing.value = view.time_constraints ?? ''
  } catch (e) {
    if (ticket !== generation || expireLocalSession(e)) return
    error.value = '读取失败，请检查凭证和读取权限后重试。'
  } finally { if (ticket === generation) loading.value = false }
}
watch(() => [props.edgeId, props.token], load, { immediate: true, flush: 'sync' })

async function mutate(action: () => Promise<unknown>) {
  if (writing.value || !detail.value || conflict.value) return
  const ticket = generation
  writing.value = true; error.value = ''
  try {
    await action()
    if (ticket !== generation) return
    emit('changed')
    await load()
  } catch (e) {
    if (ticket !== generation || expireLocalSession(e)) return
    conflict.value = !!e && typeof e === 'object' && 'status' in e && e.status === 409
    error.value = conflict.value ? '正式版本或提案状态已变化。请重新读取，再核对差异。' : '操作失败，请检查凭证、权限和输入。'
  } finally { if (ticket === generation) writing.value = false }
}
function submit() {
  if (!canSubmit.value || !detail.value || !parsed.value) return
  const body = { base_revision_id: detail.value.revision_id, conditions: parsed.value, time_constraints: timing.value, reason: reason.value.trim() }
  return mutate(() => okbApi.createEdgeProposal(props.edgeId, body, props.token))
}
function decide(p: Proposal, decision: 'approve' | 'reject') {
  const message = reviewReasons.value[p.proposal_id]?.trim() ?? ''
  if (p.status !== 'pending' || (decision === 'reject' && !message) || (decision === 'approve' && p.base_revision_id !== detail.value?.revision_id)) return
  return mutate(() => okbApi.decideEdgeProposal(props.edgeId, p.proposal_id, { decision, reason: message }, props.token))
}
const statuses: Record<string, string> = { pending: '待审核', approved: '已批准', rejected: '已驳回' }
</script>

<template>
  <section class="governance" aria-label="已发布关系治理">
    <p v-if="!edgeId">请选择已发布关系。</p>
    <p v-else-if="!hasToken">请先提供治理凭证。</p>
    <p v-if="loading" role="status">正在读取正式版本与提案…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" :disabled="writing" @click="load">重新读取</button></p>
    <template v-if="detail">
      <h3>当前正式版本</h3>
      <p>关系 <code>{{ edgeId }}</code> · 正式版本 <code>{{ detail.revision_id }}</code></p>
      <dl><dt>条件</dt><dd><pre>{{ pretty(detail.conditions ?? []) }}</pre></dd><dt>时间约束</dt><dd>{{ detail.time_constraints || '无' }}</dd></dl>
      <details><summary>修订历史（{{ detail.history.length }}）</summary>
        <p v-if="!detail.history.length">暂无历史修订。</p>
        <article v-for="rev in detail.history" :key="rev.revision_id"><strong>{{ rev.revision_id }}</strong>
          <p>上一版本：{{ rev.prev_revision_id || '无' }} · 操作人：{{ rev.changed_by }} · {{ rev.created_at }}</p>
          <p>修订理由：{{ rev.reason || '未记录' }}</p><pre>{{ rev.content_snapshot }}</pre>
        </article>
      </details>
      <h3>提出修订</h3>
      <form @submit.prevent="submit"><fieldset :disabled="writing || conflict">
        <legend>基于正式版本 {{ detail.revision_id }}</legend>
        <label>候选条件（JSON 数组）<textarea v-model="conditionText" rows="5" spellcheck="false" /></label>
        <p v-if="parsed === null" role="alert">请输入合法的条件数组，每项须含 fact_key、op 和 value。</p>
        <label>候选时间约束<textarea v-model="timing" rows="2" /></label>
        <section aria-label="修订差异"><h4>与正式版本的差异</h4>
          <template v-if="conditionsChanged"><b>条件</b><pre>原：{{ pretty(detail.conditions ?? []) }}</pre><pre>新：{{ pretty(parsed) }}</pre></template>
          <p v-if="timingChanged"><b>时间约束</b><br>原：{{ detail.time_constraints || '无' }}<br>新：{{ timing || '无' }}</p>
          <p v-if="parsed !== null && !conditionsChanged && !timingChanged">无差异</p>
        </section>
        <label>提案理由<input v-model="reason" required></label>
        <button type="submit" :disabled="!canSubmit">提交提案</button>
      </fieldset></form>
      <h3>提案（{{ detail.proposals.length }}）</h3>
      <p v-if="!detail.proposals.length">暂无提案。</p>
      <article v-for="p in detail.proposals" :key="p.proposal_id">
        <strong>{{ statuses[p.status] || p.status }} · {{ p.proposal_id }}</strong><p>基线版本：{{ p.base_revision_id }} · 提案理由：{{ p.reason }}</p>
        <p>提交人：{{ p.changed_by }} · {{ p.created_at }}</p>
        <template v-if="p.base_revision_id === detail.revision_id"><b>基线条件</b><pre>{{ pretty(detail.conditions ?? []) }}</pre><p>基线时间约束：{{ detail.time_constraints || '无' }}</p></template>
        <b>候选条件</b><pre>{{ pretty(p.conditions ?? []) }}</pre><p>候选时间约束：{{ p.time_constraints || '无' }}</p>
        <p v-if="p.reviewed_by">审核人：{{ p.reviewed_by }}</p><p v-if="p.published_revision_id">发布版本：{{ p.published_revision_id }}</p>
        <p v-if="p.review_reason">审核理由：{{ p.review_reason }}</p>
        <fieldset v-if="p.status === 'pending'" :disabled="writing || conflict"><legend>审核提案</legend>
          <p v-if="p.base_revision_id !== detail.revision_id">提案基线已过期，不可批准。</p>
          <label>审核理由（驳回必填）<input v-model="reviewReasons[p.proposal_id]"></label>
          <button type="button" :disabled="p.base_revision_id !== detail.revision_id" @click="decide(p, 'approve')">批准</button>
          <button type="button" :disabled="!reviewReasons[p.proposal_id]?.trim()" @click="decide(p, 'reject')">驳回</button>
        </fieldset>
      </article>
    </template>
  </section>
</template>

<style scoped>
.governance { line-height: 1.5; overflow-wrap: anywhere; }
fieldset, article, details { border: 1px solid var(--el-border-color, #cbd5e1); border-radius: 4px; padding: .75rem; margin: .65rem 0; min-width: 0; }
label { display: grid; gap: .2rem; margin: .5rem 0; }
input, textarea { font: inherit; box-sizing: border-box; width: 100%; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; margin: .3rem 0; }
dd { margin: 0 0 .5rem; } button, summary { cursor: pointer; } button + button { margin-left: .5rem; }
</style>
