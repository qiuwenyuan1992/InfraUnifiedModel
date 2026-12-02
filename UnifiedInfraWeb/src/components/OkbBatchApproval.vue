<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch, type PropType } from 'vue'
import { LOCAL_REVIEW_SESSION, okbApi, type PendingEdge } from '../api/okb'

const props = defineProps({
  token: { type: [String, Symbol] as PropType<string | typeof LOCAL_REVIEW_SESSION>, required: true },
})
const emit = defineEmits<{ changed: []; expired: [] }>()
const hasToken = computed(() => props.token === LOCAL_REVIEW_SESSION || (typeof props.token === 'string' && !!props.token.trim()))
const snapshot = shallowRef<{ id: string; rows: PendingEdge[] } | null>(null)
const confirmed = ref(false)
const busy = ref(false)
const message = ref('')
let generation = 0

function reset() {
  generation++
  snapshot.value = null
  confirmed.value = false
  message.value = ''
  busy.value = false
}
watch(() => props.token, reset, { flush: 'sync' })
onBeforeUnmount(reset)

function expireLocalSession(status?: number) {
  if (props.token !== LOCAL_REVIEW_SESSION || (status !== 401 && status !== 403)) return false
  reset()
  emit('expired')
  return true
}

async function preview() {
  if (!hasToken.value || busy.value) return
  reset()
  const request = generation
  busy.value = true
  try {
    const { items } = await okbApi.pendingEdges(props.token)
    if (request !== generation) return
    // 使用 getRandomValues 也支持非 HTTPS 的内网控制台。
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('')
    snapshot.value = { id, rows: items.map(item => ({ ...item })) }
  } catch (error) {
    if (request !== generation) return
    const status = (error as { status?: number } | null)?.status
    if (expireLocalSession(status)) return
    if (status === 401) message.value = '审核凭证无效（401），请更换凭证后重新预览。'
    else if (status === 403) message.value = '审核权限不足（403），无法预览待签发项。'
    else if (status === 404) message.value = '当前 OKB 后端未提供批量签发接口（404）'
    else message.value = '无法读取待签发项，请重新预览。'
  } finally {
    if (request === generation) busy.value = false
  }
}

async function approve() {
  const batch = snapshot.value
  if (!hasToken.value || busy.value || !confirmed.value || !batch?.rows.length) return
  const request = generation
  busy.value = true
  message.value = ''
  try {
    const items = batch.rows.map(({ edge_id, revision_id }) => ({ edge_id, revision_id }))
    const result = await okbApi.approveBatch({ batch_id: batch.id, items }, props.token)
    if (request !== generation) return
    reset()
    message.value = `新签发 ${result.approved} 项，已签发 ${result.already_approved} 项。`
    emit('changed')
  } catch (error) {
    if (request !== generation) return
    const status = (error as { status?: number } | null)?.status
    if (expireLocalSession(status)) return
    if (status === 409) {
      reset()
      message.value = '预览已过期，请重新预览并确认。'
    } else {
      message.value = '签发结果未确认，可使用原批次重试。'
    }
  } finally {
    if (request === generation) busy.value = false
  }
}
</script>

<template>
  <section class="okb-batch" aria-label="批量签发">
    <h3>批量签发</h3>
    <p v-if="!hasToken">请先提供审核凭证。</p>
    <button type="button" :disabled="!hasToken || busy" @click="preview">预览全部待签发关系（不含已签）</button>
    <template v-if="snapshot">
      <p>本次预览：{{ snapshot.rows.length }} 项</p>
      <template v-if="snapshot.rows.length">
        <div class="batch-table">
          <table>
            <thead><tr><th>边 ID</th><th>源节点</th><th>目标节点</th><th>修订版本</th></tr></thead>
            <tbody><tr v-for="row in snapshot.rows" :key="row.edge_id">
              <td>{{ row.edge_id }}</td><td>{{ row.source_anomaly_id }}</td><td>{{ row.target_anomaly_id }}</td><td>{{ row.revision_id }}</td>
            </tr></tbody>
          </table>
        </div>
        <label><input v-model="confirmed" type="checkbox" :disabled="busy" />我已核对以上 {{ snapshot.rows.length }} 项及其版本，确认全部签发。</label>
      </template>
    </template>
    <button type="button" :disabled="!hasToken || !snapshot?.rows.length || !confirmed || busy" @click="approve">批量签发</button>
    <p role="status">{{ busy ? '正在处理…' : message }}</p>
  </section>
</template>

<style scoped>
.batch-table { overflow-x: auto; margin-bottom: .75rem; }
th, td { padding: .25rem .5rem; text-align: left; }
.okb-batch label { display: block; margin-bottom: .5rem; }
</style>
