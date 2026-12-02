<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { LOCAL_REVIEW_SESSION, okbApi, type KnowledgeList } from '../api/okb'
import OkbBatchApproval from './OkbBatchApproval.vue'
import OkbEdgeGovernance from './OkbEdgeGovernance.vue'

const props = defineProps<{ initialEdgeId: string }>()
const emit = defineEmits<{ changed: [] }>()
const entry = ref(''), token = ref(''), selected = ref(props.initialEdgeId)
const published = ref<KnowledgeList>(), offset = ref(0), loading = ref(false), error = ref('')
const pageSize = 25
const route = ref<'idle' | 'checking' | 'available' | 'local' | 'expired' | 'unavailable'>('idle')
const available = computed(() => route.value === 'available' || route.value === 'local')
const reviewToken = computed<string | typeof LOCAL_REVIEW_SESSION>(() => route.value === 'local' ? LOCAL_REVIEW_SESSION : token.value)
const probeMessage = ref('')
function backendRequiresCredential() {
  if (['127.0.0.1', 'localhost', '[::1]'].includes(globalThis.location?.hostname ?? '')) {
    route.value = 'unavailable'
    probeMessage.value = '当前后端未启用本机免登录审核。请用新版 OKB 重启本机后端，再点「重新检测」。'
  } else {
    route.value = 'available'
  }
}
async function probe() {
  if (route.value !== 'idle' && route.value !== 'unavailable') return
  route.value = 'checking'
  probeMessage.value = '正在检测批量签发接口…'
  try {
    if (await okbApi.probePendingEdges()) route.value = 'local'
    else backendRequiresCredential()
  } catch (error) {
    const status = (error as { status?: number } | null)?.status
    if (status === 401 || status === 403) {
      backendRequiresCredential()
      return
    }
    route.value = 'unavailable'
    if (status === 404) probeMessage.value = '当前 OKB 后端未提供批量签发接口（404）'
    else if (status === undefined) probeMessage.value = '网络连接失败，请检查连接后重新检测。'
    else if (status >= 500) probeMessage.value = `OKB 服务器错误（${status}），请稍后重新检测。`
    else probeMessage.value = '未能确认批量签发接口是否可用，请重新检测。'
  }
}
onMounted(probe)
let generation = 0
onBeforeUnmount(() => { generation++ })
function clearCredential() {
  generation++
  token.value = ''; entry.value = ''; published.value = undefined; loading.value = false; error.value = ''; offset.value = 0
}
function useCredential() {
  token.value = entry.value.trim(); entry.value = ''
}
function expireSession() {
  if (route.value !== 'local') return
  clearCredential()
  route.value = 'expired'
  probeMessage.value = '本机审核不可用，请刷新审核页。'
}
async function list(start = 0) {
  if (!reviewToken.value) return
  const ticket = ++generation
  loading.value = true; error.value = ''; published.value = undefined
  try {
    const result = await okbApi.knowledge('rule', { status: 'curated', limit: pageSize, offset: start })
    if (ticket !== generation) return
    published.value = result; offset.value = start
  } catch (cause) {
    if (ticket !== generation) return
    const status = (cause as { status?: number } | null)?.status
    if (route.value === 'local' && (status === 401 || status === 403)) expireSession()
    else error.value = '读取已发布关系失败，请检查凭证与权限后重试。'
  } finally { if (ticket === generation) loading.value = false }
}
function changed() {
  emit('changed')
  if (published.value || loading.value) void list(offset.value)
}
</script>

<template>
  <section class="panel">
    <h2>关系审核工作台</h2>
    <p class="muted">待签发关系需先预览再确认。已发布关系通过提案修订，审核前不改变正式版本。</p>
    <section v-if="!available" aria-label="批量签发">
      <button type="button" disabled>批量签发</button>
      <p role="status">{{ probeMessage }}</p>
      <button v-if="route === 'unavailable'" type="button" @click="probe">重新检测</button>
    </section>
    <p v-else-if="route === 'local'" role="status">本机审核无需登录，请先预览待签发关系。</p>
    <form v-else autocomplete="off" class="credential" @submit.prevent="useCredential">
      <template v-if="!token">
        <label for="okb-review-token">专家凭证</label>
        <input id="okb-review-token" v-model="entry" type="password" autocomplete="off" autocapitalize="none" spellcheck="false" />
        <el-button native-type="submit" :disabled="!entry.trim()">使用凭证</el-button>
      </template>
      <span v-else>已提供审核凭证，权限由后端校验。</span>
      <el-button native-type="button" :disabled="!entry && !token" @click="clearCredential">清除凭证</el-button>
      <span class="muted">仅在当前审核页有效。</span>
    </form>
    <OkbBatchApproval v-if="available" :token="reviewToken" @expired="expireSession" @changed="changed" />
    <h3>已发布关系</h3>
    <el-button :disabled="!reviewToken || loading" @click="list()">浏览已发布关系</el-button>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status">正在读取…</p>
    <template v-if="published">
      <p>共 {{ published.total }} 条</p>
      <ul><li v-for="edge in published.rows" :key="edge.id">{{ edge.source_code }} → {{ edge.target_code }} · <code>{{ edge.revision_id }}</code>
        <el-button link type="primary" @click="selected = edge.id">版本与提案</el-button>
      </li></ul>
      <el-button v-if="offset" @click="list(offset - pageSize)">上一页</el-button>
      <el-button v-if="offset + pageSize < published.total" @click="list(offset + pageSize)">下一页</el-button>
    </template>
    <OkbEdgeGovernance v-if="selected && available" :edge-id="selected" :token="reviewToken" @expired="expireSession" @changed="changed" />
  </section>
</template>

<style scoped>
.credential { display: flex; align-items: center; gap: .6rem; flex-wrap: wrap; margin: 1rem 0; }
</style>
