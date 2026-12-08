<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { okbApi, type BaseOKBRelationRow, type BaseOKBRuleRow, type BaseOKBScenarioRow, type BaseOKBTypeRow } from '../api/okb'

const props = defineProps<{ page: 'baseokb:alert-types' | 'baseokb:scenarios' | 'baseokb:relations' }>()
const emit = defineEmits<{ navigate: [page: string] }>()

const loading = ref(false)
const error = ref('')
const typeResult = ref<{ rows: BaseOKBTypeRow[]; total: number } | null>(null)
const ruleResult = ref<{ rows: BaseOKBRuleRow[]; total: number } | null>(null)
const scenarioResult = ref<{ rows: BaseOKBScenarioRow[]; total: number } | null>(null)
const relationResult = ref<{ rows: BaseOKBRelationRow[]; total: number } | null>(null)

const typeFilter = reactive({ domain: '', q: '' })
const ruleFilter = reactive({ domain: '', l2Type: '', q: '', enabled: '' })
const scenarioFilter = reactive({ q: '' })
const relationFilter = reactive({ q: '', relationType: '', propagationKind: '' })
const pageSize = ref(20)
const pageOffset = reactive({ types: 0, rules: 0, scenarios: 0, relations: 0 })

const domainOptions = [
  { label: '服务器', value: 'server' },
  { label: '网络', value: 'network' },
  { label: 'DCI', value: 'dci' },
]

const activePage = computed(() => props.page)

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    if (activePage.value === 'baseokb:alert-types') {
      const [types, rules] = await Promise.all([
        okbApi.baseokbTypes({ ...typeFilter, limit: pageSize.value, offset: pageOffset.types }),
        okbApi.baseokbRules({ ...ruleFilter, limit: pageSize.value, offset: pageOffset.rules }),
      ])
      typeResult.value = types
      ruleResult.value = rules
    } else if (activePage.value === 'baseokb:scenarios') {
      scenarioResult.value = await okbApi.baseokbScenarios({ ...scenarioFilter, limit: pageSize.value, offset: pageOffset.scenarios })
    } else {
      relationResult.value = await okbApi.baseokbRelations({ ...relationFilter, limit: pageSize.value, offset: pageOffset.relations })
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'BaseOKB 数据加载失败'
  } finally {
    loading.value = false
  }
}

function resetAndLoad() {
  pageOffset.types = 0
  pageOffset.rules = 0
  pageOffset.scenarios = 0
  pageOffset.relations = 0
  void loadAll()
}

function previous(section: 'types' | 'rules' | 'scenarios' | 'relations') {
  pageOffset[section] = Math.max(0, pageOffset[section] - pageSize.value)
  void loadAll()
}

function next(section: 'types' | 'rules' | 'scenarios' | 'relations') {
  pageOffset[section] += pageSize.value
  void loadAll()
}

function openRules(l2Type: string) {
  emit('navigate', 'baseokb:alert-types')
  ruleFilter.l2Type = l2Type
  resetAndLoad()
}

function openRelationsByType(l2Type: string) {
  emit('navigate', 'baseokb:relations')
  relationFilter.q = l2Type
  resetAndLoad()
}

function copyRef(value: string) {
  void navigator.clipboard?.writeText(value)
  void ElMessage.success('已复制')
}

onMounted(loadAll)
</script>

<template>
  <div class="baseokb-console">
    <el-alert type="warning" show-icon :closable="false" class="spaced"
      title="BaseOKB 当前是 l2_draft_v0.1 结构基线"
      description="以下数据为 expert_hypothesis 投影，incident_support_count=0，尚无真实事故验证。" />
    <el-alert v-if="error" type="error" show-icon :closable="false" class="spaced" :title="error" />

    <section v-if="activePage === 'baseokb:alert-types'" class="panel">
      <div class="panel-title">
        <div><h2>告警类型</h2><span class="muted">L2 类型与规则入口</span></div>
        <el-button type="primary" :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button>
      </div>
      <div class="filters">
        <el-input v-model="typeFilter.q" placeholder="搜索 L2 / 名称" clearable @keyup.enter="resetAndLoad" />
        <el-select v-model="typeFilter.domain" placeholder="全部来源域" clearable @change="resetAndLoad">
          <el-option v-for="item in domainOptions" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </div>
      <el-table v-loading="loading" :data="typeResult?.rows ?? []" row-key="id" class="task-table">
        <el-table-column label="L2 类型" min-width="260"><template #default="{ row }"><el-button link type="primary" class="mono" @click="openRules(row.l2_type)">{{ row.l2_type }}</el-button></template></el-table-column>
        <el-table-column prop="l2_name" label="名称" min-width="150" />
        <el-table-column prop="domains" label="来源域" width="130" />
        <el-table-column prop="candidate_count" label="candidate" width="100" />
        <el-table-column prop="rule_count" label="规则" width="80" />
        <el-table-column prop="enabled_count" label="启用" width="80" />
        <el-table-column label="事故支持" width="90"><template #default="{ row }">{{ row.incident_support_count }}</template></el-table-column>
      </el-table>
      <div class="pagination"><span class="muted">L2 类型 {{ typeResult?.total ?? 0 }} 条</span><el-button :disabled="!pageOffset.types" @click="previous('types')">上一页</el-button><el-button :disabled="(pageOffset.types + pageSize) >= (typeResult?.total ?? 0)" @click="next('types')">下一页</el-button></div>

      <div class="panel-title" style="margin-top:24px">
        <div><h2>告警规则</h2><span class="muted">规则 → candidate/family → L2</span></div>
      </div>
      <div class="filters">
        <el-input v-model="ruleFilter.q" placeholder="搜索规则 / candidate / family" clearable @keyup.enter="resetAndLoad" />
        <el-select v-model="ruleFilter.domain" placeholder="全部来源域" clearable @change="resetAndLoad">
          <el-option v-for="item in domainOptions" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-select v-model="ruleFilter.enabled" placeholder="全部启用状态" clearable @change="resetAndLoad">
          <el-option label="启用" value="true" /><el-option label="停用" value="false" />
        </el-select>
      </div>
      <el-table v-loading="loading" :data="ruleResult?.rows ?? []" row-key="id" class="task-table">
        <el-table-column prop="rule_name" label="规则名称" min-width="220" show-overflow-tooltip />
        <el-table-column prop="record_uid" label="record_uid" min-width="130" />
        <el-table-column prop="domain" label="域" width="90" />
        <el-table-column label="启用" width="75"><template #default="{ row }"><el-tag :type="row.enabled ? 'success' : 'info'" size="small">{{ row.enabled ? '是' : '否' }}</el-tag></template></el-table-column>
        <el-table-column prop="candidate_fault_type" label="candidate" min-width="200" show-overflow-tooltip />
        <el-table-column prop="family_type" label="family" min-width="190" show-overflow-tooltip />
        <el-table-column label="L2" min-width="230"><template #default="{ row }"><el-button link type="primary" class="mono" @click="openRules(row.l2_type)">{{ row.l2_type }}</el-button></template></el-table-column>
        <el-table-column label="操作" width="130" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="openRelationsByType(row.l2_type)">传播</el-button><el-button link @click="copyRef(row.record_uid)">复制</el-button></template></el-table-column>
      </el-table>
      <div class="pagination"><span class="muted">规则 {{ ruleResult?.total ?? 0 }} 条</span><el-button :disabled="!pageOffset.rules" @click="previous('rules')">上一页</el-button><el-button :disabled="(pageOffset.rules + pageSize) >= (ruleResult?.total ?? 0)" @click="next('rules')">下一页</el-button></div>
    </section>

    <section v-else-if="activePage === 'baseokb:scenarios'" class="panel">
      <div class="panel-title"><div><h2>故障场景</h2><span class="muted">21 个结构基线场景</span></div><el-button type="primary" :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button></div>
      <div class="filters"><el-input v-model="scenarioFilter.q" placeholder="搜索场景 / 描述" clearable @keyup.enter="resetAndLoad" /></div>
      <el-table v-loading="loading" :data="scenarioResult?.rows ?? []" row-key="id" class="task-table">
        <el-table-column prop="scenario_id" label="场景 ID" min-width="230" />
        <el-table-column prop="name" label="名称" min-width="170" />
        <el-table-column prop="description" label="描述" min-width="320" show-overflow-tooltip />
        <el-table-column label="关系数" width="85"><template #default="{ row }">{{ row.relation_ids.length }}</template></el-table-column>
      </el-table>
      <div class="pagination"><span class="muted">场景 {{ scenarioResult?.total ?? 0 }} 条</span><el-button :disabled="!pageOffset.scenarios" @click="previous('scenarios')">上一页</el-button><el-button :disabled="(pageOffset.scenarios + pageSize) >= (scenarioResult?.total ?? 0)" @click="next('scenarios')">下一页</el-button></div>
    </section>

    <section v-else class="panel">
      <div class="panel-title"><div><h2>传播关系</h2><span class="muted">69 条共享关系</span></div><el-button type="primary" :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button></div>
      <div class="filters">
        <el-input v-model="relationFilter.q" placeholder="搜索关系 / 类型" clearable @keyup.enter="resetAndLoad" />
        <el-select v-model="relationFilter.relationType" placeholder="全部关系类型" clearable @change="resetAndLoad">
          <el-option label="trigger" value="trigger" /><el-option label="risk" value="risk" /><el-option label="indicate" value="indicate" />
        </el-select>
        <el-select v-model="relationFilter.propagationKind" placeholder="全部跨域语义" clearable @change="resetAndLoad">
          <el-option label="对象域跨域" value="object_cross_domain" /><el-option label="实例待判" value="instance_dependent" />
        </el-select>
      </div>
      <el-table v-loading="loading" :data="relationResult?.rows ?? []" row-key="id" class="task-table">
        <el-table-column prop="relation_id" label="关系 ID" min-width="155" />
        <el-table-column label="传播" min-width="420"><template #default="{ row }"><span class="mono">{{ row.from_type }}</span> <span class="muted">→</span> <span class="mono">{{ row.to_type }}</span></template></el-table-column>
        <el-table-column prop="relation_type" label="类型" width="90" />
        <el-table-column label="条件" min-width="180"><template #default="{ row }">{{ row.conditions.join(', ') || '—' }}</template></el-table-column>
        <el-table-column label="跨域语义" width="130"><template #default="{ row }">{{ row.propagation_kind || '—' }}</template></el-table-column>
        <el-table-column label="场景" min-width="150"><template #default="{ row }">{{ row.scenario_ids.join(', ') || '—' }}</template></el-table-column>
        <el-table-column label="事故支持" width="90"><template #default="{ row }">{{ row.incident_support_count }}</template></el-table-column>
      </el-table>
      <div class="pagination"><span class="muted">关系 {{ relationResult?.total ?? 0 }} 条</span><el-button :disabled="!pageOffset.relations" @click="previous('relations')">上一页</el-button><el-button :disabled="(pageOffset.relations + pageSize) >= (relationResult?.total ?? 0)" @click="next('relations')">下一页</el-button></div>
    </section>
  </div>
</template>
