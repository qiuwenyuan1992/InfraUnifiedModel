<script setup lang="ts">
// 知识添加环治理台（api-boundaries v2.3）：诊断上报的知识空白 + 新边候选的专家裁决界面。
// 纪律对齐后端：AI 提案永为候选；approve 只落 draft 边（升 curated 走既有签发流），
// reject 留痕不落边。队列读走治理通道（本机会话探测 + 凭证回退，对齐 OkbReviewWorkbench），
// 提案走诊断可写通道（无凭据）。
import { computed, onMounted, ref, shallowRef, watch, type PropType } from 'vue'
import { LOCAL_REVIEW_SESSION, okbApi, type EdgeCandidateRow, type GovernanceAuth, type KnowledgeGapRow } from '../api/okb'

// 本机免登录审核会话标记由父页面注入（测试注入伪 Symbol）；生产默认走 LOCAL_REVIEW_SESSION。
const props = defineProps({
  localSession: { type: [String, Symbol] as PropType<typeof LOCAL_REVIEW_SESSION>, default: () => LOCAL_REVIEW_SESSION },
})
const emit = defineEmits<{ changed: []; expired: [] }>()

const route = ref<'checking' | 'local' | 'credential'>('checking')
const probeMessage = ref('')
const tokenEntry = ref('')
const token = ref('')
const reviewToken = computed<GovernanceAuth>(() => (route.value === 'local' ? props.localSession : token.value))
const hasToken = computed(() => route.value === 'local' || !!token.value.trim())

async function probe() {
  route.value = 'checking'
  probeMessage.value = '正在检测本机审核会话…'
  try {
    if (await okbApi.probePendingEdges()) route.value = 'local'
    else probeMessage.value = '当前后端未启用本机免登录审核，请输入专家凭证。'
  } catch (error) {
    const status = (error as { status?: number } | null)?.status
    if (status === 404) probeMessage.value = '当前 OKB 后端未提供治理接口（404），请用 v2.3 以上后端。'
    else if (status === undefined) probeMessage.value = '网络连接失败，请检查连接后重新检测。'
    else probeMessage.value = '未能确认本机审核会话，请输入专家凭证。'
  }
  if (route.value === 'local') {
    probeMessage.value = ''
    await load()
  }
}
function useToken() {
  token.value = tokenEntry.value.trim()
  tokenEntry.value = ''
  if (token.value) load()
}
function clearCredential() {
  token.value = ''
  reset()
}
function expireLocalSession(status?: number) {
  if (route.value !== 'local' || (status !== 401 && status !== 403)) return false
  route.value = 'credential'
  probeMessage.value = '本机审核会话已失效，请输入专家凭证。'
  reset()
  emit('expired')
  return true
}
onMounted(probe)

const gapStatus = ref<'pending' | 'resolved'>('pending')
const candStatus = ref<'pending' | 'approved' | 'rejected'>('pending')
const gaps = shallowRef<KnowledgeGapRow[]>([])
const candidates = shallowRef<EdgeCandidateRow[]>([])
const loading = ref(false)
const decidingId = ref('')
const message = ref('')
let generation = 0

function reset() {
  generation++
  gaps.value = []
  candidates.value = []
  decidingId.value = ''
  message.value = ''
  loading.value = false
  approvingId.value = ''
  rejectingId.value = ''
  rejectReason.value = ''
}
watch(reviewToken, reset, { flush: 'sync' })

async function load() {
  if (!hasToken.value || loading.value) return
  const request = generation
  loading.value = true
  message.value = ''
  try {
    const [gapResult, candResult] = await Promise.all([
      okbApi.knowledgeGaps(gapStatus.value, reviewToken.value),
      okbApi.edgeCandidates(candStatus.value, reviewToken.value),
    ])
    if (request !== generation) return
    gaps.value = gapResult.items.map(item => ({ ...item }))
    candidates.value = candResult.items.map(item => ({ ...item }))
  } catch (error) {
    if (request !== generation) return
    const status = (error as { status?: number } | null)?.status
    if (expireLocalSession(status)) return
    if (status === 401) message.value = '审核凭证无效（401），请更换凭证后重新加载。'
    else if (status === 403) message.value = '审核权限不足（403），无法读取添加环队列。'
    else if (status === 404) message.value = '当前 OKB 后端未提供知识添加环接口（404），请用 v2.3 以上后端。'
    else message.value = '无法读取添加环队列，请重新加载。'
  } finally {
    if (request === generation) loading.value = false
  }
}
watch([gapStatus, candStatus], () => { if (hasToken.value) load() })

// ---------- 候选裁决：两步确认（approve）/ 理由必填（reject） ----------

const approvingId = ref('')
const rejectingId = ref('')
const rejectReason = ref('')

async function refreshAfterDecision() {
  approvingId.value = ''
  rejectingId.value = ''
  rejectReason.value = ''
  // 裁决改变两个队列（候选出队、空白闭环），各自按当前筛选重读
  const request = generation
  const [gapResult, candResult] = await Promise.all([
    okbApi.knowledgeGaps(gapStatus.value, reviewToken.value),
    okbApi.edgeCandidates(candStatus.value, reviewToken.value),
  ])
  if (request !== generation) return
  gaps.value = gapResult.items.map(item => ({ ...item }))
  candidates.value = candResult.items.map(item => ({ ...item }))
}

async function decide(row: EdgeCandidateRow, decision: 'approve' | 'reject', reason: string) {
  if (!hasToken.value || decidingId.value || row.status !== 'pending') return
  if (decision === 'reject' && !reason.trim()) {
    message.value = '驳回必须填写理由（留痕供提案人核对）。'
    return
  }
  const request = generation
  decidingId.value = row.candidate_id
  message.value = ''
  try {
    const result = await okbApi.decideEdgeCandidate(row.candidate_id, decision, reason, reviewToken.value)
    if (request !== generation) return
    if (decision === 'approve') {
      message.value = `已签发为 draft 边 ${result.published_edge_id}（修订 ${result.published_revision_id}），升 curated 走既有签发流。`
    } else {
      message.value = `候选 ${result.candidate_id.slice(0, 8)} 已驳回（留痕不落边）。`
    }
    await refreshAfterDecision()
    emit('changed')
  } catch (error) {
    if (request !== generation) return
    const status = (error as { status?: number } | null)?.status
    if (expireLocalSession(status)) return
    if (status === 409) {
      message.value = '候选状态已变化（409），队列已重新加载。'
      await refreshAfterDecision()
    } else if (status === 401) message.value = '审核凭证无效（401），请更换凭证后重试。'
    else if (status === 403) message.value = '审核权限不足（403），只有专家可裁决。'
    else message.value = '裁决未完成，请重试。'
  } finally {
    if (request === generation) decidingId.value = ''
  }
}

// ---------- 新边候选提案（诊断可写通道，无需治理凭据） ----------

const showForm = ref(false)
const formBusy = ref(false)
const formMessage = ref('')
const form = ref({ source_stable_code: '', target_stable_code: '', edge_kind: 'causal' as 'causal' | 'same_event' | 'same_family', edge_type: 'trigger' as 'trigger' | 'indicate' | 'mitigate' | 'prevent', reason: '', gap_id: '' })

function proposeFromGap(row: KnowledgeGapRow) {
  showForm.value = true
  form.value.gap_id = row.gap_id
  form.value.source_stable_code = row.anomaly_code
  form.value.target_stable_code = ''
  form.value.reason = ''
  formMessage.value = ''
}

async function submitProposal() {
  if (formBusy.value) return
  const input = form.value
  if (!input.source_stable_code.trim() || !input.target_stable_code.trim() || !input.reason.trim()) {
    formMessage.value = '源/目标节点与提案理由均必填。'
    return
  }
  if (input.source_stable_code.trim() === input.target_stable_code.trim()) {
    formMessage.value = '源与目标不能相同（自环边无因果意义）。'
    return
  }
  const request = generation
  formBusy.value = true
  formMessage.value = ''
  try {
    const result = await okbApi.createEdgeCandidate({
      source_stable_code: input.source_stable_code.trim(),
      target_stable_code: input.target_stable_code.trim(),
      edge_kind: input.edge_kind,
      edge_type: input.edge_kind === 'causal' ? input.edge_type : undefined,
      reason: input.reason.trim(),
      gap_id: input.gap_id.trim() || undefined,
    })
    if (request !== generation) return
    formMessage.value = `候选已提交（${result.status}，${result.candidate_id.slice(0, 8)}），待专家裁决。`
    form.value.reason = ''
    if (hasToken.value) await refreshAfterDecision()
  } catch (error) {
    if (request !== generation) return
    formMessage.value = (error as Error).message || '提案未提交，请重试。'
  } finally {
    if (request === generation) formBusy.value = false
  }
}

function edgeKindLabel(kind: string) {
  return ({ causal: '因果', same_event: '同事件', same_family: '同族' })[kind] ?? kind
}
function edgeTypeLabel(type: string) {
  return ({ trigger: '触发', indicate: '指示', mitigate: '缓解', prevent: '预防' })[type] ?? type
}
</script>

<template>
  <section class="panel" aria-label="知识添加环">
    <div class="addition-toolbar">
      <el-button type="primary" :disabled="!hasToken || loading" :loading="loading" @click="load">加载队列</el-button>
      <el-button @click="showForm = !showForm">{{ showForm ? '收起提案表单' : '提新边候选' }}</el-button>
      <span class="addition-hint">AI 提案永为候选；专家 approve 只落 draft 边，升 curated 走既有签发流。</span>
    </div>
    <p v-if="route === 'checking'" role="status">{{ probeMessage }}</p>
    <div v-else-if="route === 'credential'" class="addition-credential">
      <label for="okb-addition-token">专家凭证
        <input id="okb-addition-token" v-model="tokenEntry" type="password" autocomplete="off" autocapitalize="none" spellcheck="false" />
      </label>
      <el-button type="primary" :disabled="!tokenEntry && !token" @click="useToken">使用凭证</el-button>
      <el-button v-if="token" native-type="button" @click="clearCredential">清除凭证</el-button>
      <span class="addition-hint">{{ probeMessage }}</span>
    </div>

    <template v-if="showForm">
      <div class="addition-form">
        <div class="addition-form-row">
          <label>源节点 stable_code<input v-model="form.source_stable_code" placeholder="如 gpu.xid.154" /></label>
          <label>目标节点 stable_code<input v-model="form.target_stable_code" placeholder="如 server.sys.crash.unexpected" /></label>
          <label>边语义
            <select v-model="form.edge_kind">
              <option value="causal">causal 因果</option>
              <option value="same_event">same_event 同事件</option>
              <option value="same_family">same_family 同族</option>
            </select>
          </label>
          <label v-if="form.edge_kind === 'causal'">边类型
            <select v-model="form.edge_type">
              <option value="trigger">trigger 触发</option>
              <option value="indicate">indicate 指示</option>
              <option value="mitigate">mitigate 缓解</option>
              <option value="prevent">prevent 预防</option>
            </select>
          </label>
        </div>
        <label>关联知识空白 gap_id（可空）<input v-model="form.gap_id" placeholder="从空白行「补图提案」自动带入" /></label>
        <label>提案理由（必填）<textarea v-model="form.reason" rows="2" placeholder="依据：官方文档语义 / 工单印证 / 专家经验" /></label>
        <el-button type="primary" :disabled="formBusy" @click="submitProposal">{{ formBusy ? '提交中…' : '提交候选' }}</el-button>
        <p role="status">{{ formMessage }}</p>
      </div>
    </template>

    <h3>知识空白（{{ gapStatus === 'pending' ? '待补图' : '已闭环' }} {{ gaps.length }}）</h3>
    <div class="addition-toolbar">
      <el-radio-group v-model="gapStatus" :disabled="loading">
        <el-radio-button value="pending">待补图</el-radio-button>
        <el-radio-button value="resolved">已闭环</el-radio-button>
      </el-radio-group>
    </div>
    <div class="addition-table">
      <table>
        <thead><tr><th>空白节点</th><th>诊断引用（幂等键）</th><th>空白上下文</th><th>上报人</th><th>上报时间</th><th v-if="gapStatus === 'resolved'">闭环候选</th><th v-if="gapStatus === 'pending'">操作</th></tr></thead>
        <tbody>
          <tr v-if="!gaps.length"><td :colspan="gapStatus === 'pending' ? 6 : 6" class="table-empty">{{ hasToken ? '当前筛选下无知识空白' : '提供凭证后加载' }}</td></tr>
          <tr v-for="row in gaps" :key="row.gap_id">
            <td class="mono">{{ row.anomaly_code }}</td>
            <td class="mono">{{ row.diagnosis_ref }}</td>
            <td>{{ row.notes || '—' }}</td>
            <td>{{ row.operator_id || '—' }}</td>
            <td>{{ row.created_at?.replace('T', ' ').replace(/[Z+].*$/, '') || '—' }}</td>
            <td v-if="gapStatus === 'resolved'" class="mono">{{ row.candidate_id ? row.candidate_id.slice(0, 8) : '—' }}</td>
            <td v-if="gapStatus === 'pending'"><el-button link type="primary" :disabled="!hasToken" @click="proposeFromGap(row)">补图提案</el-button></td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3>新边候选（{{ candStatus === 'pending' ? '待裁决' : candStatus === 'approved' ? '已签发' : '已驳回' }} {{ candidates.length }}）</h3>
    <div class="addition-toolbar">
      <el-radio-group v-model="candStatus" :disabled="loading">
        <el-radio-button value="pending">待裁决</el-radio-button>
        <el-radio-button value="approved">已签发</el-radio-button>
        <el-radio-button value="rejected">已驳回</el-radio-button>
      </el-radio-group>
    </div>
    <div class="addition-table">
      <table>
        <thead><tr>
          <th>提案（源 → 目标）</th><th>提案理由</th><th>提案人 / 关联空白</th>
          <th v-if="candStatus !== 'pending'">裁决留痕</th><th v-if="candStatus === 'pending'">裁决</th>
        </tr></thead>
        <tbody>
          <tr v-if="!candidates.length"><td :colspan="candStatus === 'pending' ? 4 : 4" class="table-empty">{{ hasToken ? '当前筛选下无候选' : '提供凭证后加载' }}</td></tr>
          <tr v-for="row in candidates" :key="row.candidate_id">
            <td>
              <span class="mono">{{ row.source_stable_code }}</span>
              <span class="addition-arrow"> —{{ row.edge_kind === 'causal' ? edgeTypeLabel(row.edge_type) : edgeKindLabel(row.edge_kind) }}→ </span>
              <span class="mono">{{ row.target_stable_code }}</span>
            </td>
            <td>{{ row.reason }}</td>
            <td>
              <div>{{ row.proposed_by || '—' }}</div>
              <div v-if="row.gap_id" class="table-secondary mono">{{ row.gap_id.slice(0, 8) }}</div>
            </td>
            <td v-if="candStatus !== 'pending'">
              <div>{{ row.reviewed_by }}：<span v-if="row.status === 'approved'" class="mono">{{ row.published_edge_id }}</span><span v-else>{{ row.review_reason || '—' }}</span></div>
              <div v-if="row.status === 'approved'" class="table-secondary mono">修订 {{ row.published_revision_id }}</div>
            </td>
            <td v-if="candStatus === 'pending'">
              <div v-if="approvingId === row.candidate_id" class="addition-decide">
                <el-button size="small" type="primary" :loading="decidingId === row.candidate_id" @click="decide(row, 'approve', '')">确认签发 draft 边</el-button>
                <el-button size="small" :disabled="!!decidingId" @click="approvingId = ''">取消</el-button>
              </div>
              <div v-else-if="rejectingId === row.candidate_id" class="addition-decide">
                <input v-model="rejectReason" class="addition-reject-input" placeholder="驳回理由（必填）" />
                <el-button size="small" type="danger" :loading="decidingId === row.candidate_id" @click="decide(row, 'reject', rejectReason)">确认驳回</el-button>
                <el-button size="small" :disabled="!!decidingId" @click="rejectingId = ''; rejectReason = ''">取消</el-button>
              </div>
              <div v-else class="addition-decide">
                <el-button link type="primary" :disabled="!!decidingId || !hasToken" @click="approvingId = row.candidate_id">通过</el-button>
                <el-button link type="danger" :disabled="!!decidingId || !hasToken" @click="rejectingId = row.candidate_id">驳回</el-button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p role="status">{{ loading ? '正在处理…' : message }}</p>
  </section>
</template>

<style scoped>
.addition-toolbar { display: flex; align-items: center; gap: 12px; margin: 10px 0; flex-wrap: wrap; }
.addition-credential { display: flex; align-items: center; gap: 12px; margin: 10px 0; flex-wrap: wrap; }
.addition-credential label { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.addition-credential input { padding: 6px 8px; border: 1px solid #dcdfe6; border-radius: 4px; width: 220px; }
.addition-hint { color: #8a97a8; font-size: 12px; }
.addition-form { border: 1px solid #dcdfe6; border-radius: 6px; padding: 12px; margin-bottom: 14px; }
.addition-form label { display: block; margin: 6px 0; font-size: 13px; }
.addition-form input, .addition-form textarea, .addition-form select { width: 100%; box-sizing: border-box; margin-top: 4px; padding: 6px 8px; border: 1px solid #dcdfe6; border-radius: 4px; }
.addition-form-row { display: flex; gap: 12px; }
.addition-form-row label { flex: 1; }
h3 { margin: 18px 0 4px; }
.addition-table { overflow-x: auto; border: 1px solid #ebeef5; border-radius: 6px; }
.addition-table table { width: 100%; border-collapse: collapse; font-size: 13px; }
.addition-table th, .addition-table td { padding: 8px 12px; text-align: left; border-bottom: 1px solid #ebeef5; vertical-align: top; }
.addition-table th { background: #f5f7fa; color: #606266; font-weight: 600; white-space: nowrap; }
.addition-table tbody tr:last-child td { border-bottom: none; }
.addition-table tbody tr:hover { background: #f5f7fa; }
.table-empty { text-align: center; color: #8a97a8; padding: 22px 0 !important; }
.addition-decide { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.addition-reject-input { width: 150px; padding: 5px 8px; border: 1px solid #dcdfe6; border-radius: 4px; font-size: 12px; }
.addition-arrow { color: #6c8bb1; }
.table-secondary { color: #8a97a8; font-size: 12px; }
:deep(.mono), .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
</style>
