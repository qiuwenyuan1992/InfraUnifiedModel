<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import type { BaseOkbOverview } from '../api/baseokb'
import { baseOkbApi } from '../api/baseokb'

const props = defineProps<{ page: string }>()
const emit = defineEmits<{ (event: 'navigate', page: string): void }>()

const overview = ref<BaseOkbOverview | null>(null)
const overviewError = ref('')
const overviewLoading = ref(false)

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

onMounted(loadOverview)

const titles: Record<string, { title: string; desc: string }> = {
  'baseokb:overview': { title: 'BaseOKB 总览', desc: '当前 L2 结构基线的规模、权威源与证据状态。' },
  'baseokb:types': { title: '告警类型', desc: '按 L2 类型查看 candidate、规则数、来源域与事故支持状态。' },
  'baseokb:rules': { title: '告警规则', desc: '从原始告警规则到 candidate、family 与 L2 类型的 lineage。' },
  'baseokb:scenarios': { title: '故障场景', desc: '按场景查看 trigger 主链与关系引用。' },
  'baseokb:relations': { title: '传播关系', desc: '查看 trigger / risk / indicate 与跨域语义裁决。' },
}

const current = computed(() => titles[props.page] ?? { title: 'BaseOKB', desc: '' })

watch(() => props.page, () => {
  if (props.page === 'baseokb:overview') void loadOverview()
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
      </div>
      <el-alert type="warning" :closable="false" show-icon class="spaced"
        title="BaseOKB 当前是 L2 draft 结构基线"
        description="expert_hypothesis · incident_support_count=0 · 尚无真实事故验证；页面只读消费权威文件，不把 draft 提升为 curated。" />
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
        <el-descriptions v-if="overview" title="权威源" :column="1" border class="spaced">
          <el-descriptions-item v-for="source in overview.authority" :key="source" :label="source">{{ source }}</el-descriptions-item>
        </el-descriptions>
      </template>

      <div class="baseokb-actions">
        <el-button v-if="page !== 'baseokb:overview'" link type="primary" @click="emit('navigate', 'baseokb:overview')">返回总览</el-button>
      </div>
    </section>
  </div>
</template>
