<template>
  <div class="okb-console">
    <el-alert v-if="connectionError" type="error" :closable="false" show-icon class="spaced"
      title="OKB 服务不可达"
      :description="`${connectionError}——请确认 OKB 后端已启动（默认 :18090）且 Vite 代理已配置 /api → OKB。`" />

    <!-- 知识清单 -->
    <template v-if="page === 'okb:list'">
      <section class="panel">
        <div class="panel-title">
          <div><h2>知识总览</h2><span class="muted">按场景或类型浏览库内全部知识</span></div>
          <div class="okb-toolbar">
            <el-radio-group v-model="listView" size="small">
              <el-radio-button value="scenarios">场景卡片</el-radio-button>
              <el-radio-button value="groups">分类列表</el-radio-button>
            </el-radio-group>
            <template v-if="listView === 'groups'">
              <el-input v-model="listFilter.q" placeholder="搜索编码 / 名称 / signature" clearable class="okb-search" @keyup.enter="loadAllLists" />
              <el-select v-model="listFilter.status" placeholder="全部状态" clearable class="okb-select">
                <el-option label="curated" value="curated" /><el-option label="draft" value="draft" />
              </el-select>
              <el-button type="primary" :icon="Refresh" :loading="loading.list" @click="loadAllLists">刷新</el-button>
              <el-tag v-if="listFiltered" type="warning" size="small" closable @close="clearListFilter">
                筛选中：{{ listFilter.q || listFilter.status }}
              </el-tag>
            </template>
          </div>
        </div>

        <!-- 场景卡片墙 -->
        <div v-if="listView === 'scenarios'">
          <el-empty v-if="scenarioCards && scenarioCards.length === 0"
            description="尚无场景；场景是领域内有主题的知识分组，可经 POST /api/v1/scenarios 定义" :image-size="80" />
          <div v-else class="okb-cards">
            <div v-for="card in scenarioCards ?? []" :key="card.code" class="okb-card"
              :style="{ '--domain-color': DOMAIN_COLORS[card.domain] ?? DOMAIN_COLORS.other }"
              @click="doScenarioDetail(card.code)">
              <div class="okb-card-head">
                <i class="okb-card-dot" />
                <span class="okb-card-name">{{ card.name }}</span>
                <span class="muted">{{ domainLabel(card.domain) }}</span>
              </div>
              <div class="okb-card-desc">{{ card.description || card.code }}</div>
              <div class="okb-card-stats">
                <span><b>{{ card.node_count }}</b> 节点</span>
                <span><b>{{ card.edge_count }}</b> 边<template v-if="card.draft_edges > 0">（含 {{ card.draft_edges }} 草稿）</template></span>
                <span><b>{{ card.alert_count }}</b> 告警入口</span>
                <span v-if="card.mitigation_count > 0"><b>{{ card.mitigation_count }}</b> 处置</span>
              </div>
              <div v-if="card.edge_count > 0" class="okb-card-health">
                <el-progress :percentage="edgeHealth(card)" :stroke-width="6"
                  :color="edgeHealth(card) === 100 ? '#38a078' : '#d79b35'" />
                <span class="muted">{{ card.curated_edges }}/{{ card.edge_count }} 边已核</span>
              </div>
            </div>
          </div>
        </div>

        <!-- 分类折叠列表（原视图） -->
        <template v-else>
        <el-collapse v-model="listOpen" class="okb-collapse">
          <el-collapse-item name="anomaly">
            <template #title>
              <span class="okb-section-name"><el-icon><Warning /></el-icon>异常类型（节点）</span>
              <span class="muted">{{ listAnomaly?.total ?? '—' }} 条 · {{ anomalyByDomain.length }} 个领域</span>
            </template>
            <div v-for="group in anomalyByDomain" :key="group.domain" class="okb-domain-group">
              <div class="okb-domain-head">
                <i :style="{ background: DOMAIN_COLORS[group.domain] ?? DOMAIN_COLORS.other }" />
                <span>{{ domainLabel(group.domain) }}</span>
                <span class="muted">{{ group.rows.length }} 条</span>
              </div>
              <el-table :data="group.rows" size="small" class="task-table" row-key="id">
                <el-table-column prop="stable_code" label="异常编码" min-width="200" show-overflow-tooltip />
                <el-table-column prop="name" label="名称" min-width="140" />
                <el-table-column label="状态" width="90">
                  <template #default="{ row }"><el-tag :type="row.status === 'curated' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag></template>
                </el-table-column>
                <el-table-column label="更新时间" min-width="150">
                  <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
                </el-table-column>
                <el-table-column label="操作" width="130" fixed="right">
                  <template #default="{ row }">
                    <el-button link type="primary" size="small" @click="goto('okb:query', row.stable_code, true)">trace</el-button>
                    <el-button link size="small" @click="doEvidence(row.stable_code)">证据</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
            <el-empty v-if="listAnomaly && anomalyByDomain.length === 0" description="暂无异常类型" :image-size="60" />
          </el-collapse-item>
          <el-collapse-item name="rule">
            <template #title>
              <span class="okb-section-name"><el-icon><Link /></el-icon>因果规则（边）</span>
              <span class="muted">{{ listRule?.total ?? '—' }} 条</span>
            </template>
            <el-table :data="listRule?.rows ?? []" size="small" class="task-table" row-key="id">
              <el-table-column label="因果（源 → 目标）" min-width="260">
                <template #default="{ row }"><span class="mono">{{ row.source_code }}</span><el-icon class="okb-arrow"><ArrowRight /></el-icon><span class="mono">{{ row.target_code }}</span></template>
              </el-table-column>
              <el-table-column label="类型" width="95">
                <template #default="{ row }">
                  <el-tag :type="row.edge_type === 'mitigate' ? '' : row.edge_type === 'indicate' ? 'info' : 'primary'" size="small">{{ edgeTypeLabel(row.edge_type) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="证据等级" width="120">
                <template #default="{ row }"><el-tag :type="levelTag(row.evidence_level)" size="small">{{ levelLabel(row.evidence_level) }}</el-tag></template>
              </el-table-column>
              <el-table-column label="置信度" width="85">
                <template #default="{ row }">{{ row.confidence.toFixed(2) }}</template>
              </el-table-column>
              <el-table-column label="印证" width="80">
                <template #default="{ row }">{{ row.case_support_count }} 工单</template>
              </el-table-column>
              <el-table-column label="状态" width="100">
                <template #default="{ row }">
                  <el-tag :type="row.status === 'curated' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag>
                  <el-tag v-if="row.review_flagged" type="danger" size="small">待复核</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="180" fixed="right">
                <template #default="{ row }">
                  <el-button link size="small" @click="doEvidence(row.id)">证据</el-button>
                  <el-button link type="success" size="small" @click="doConfirmEdge(row.id)">确认</el-button>
                  <el-button link type="danger" size="small" @click="doRejectEdge(row.id)">否决</el-button>
                  <el-button link size="small" @click="report.edgeId = row.id; goto('okb:report')">反馈</el-button>
                </template>
              </el-table-column>
              <template #empty><el-empty description="暂无因果规则" :image-size="60" /></template>
            </el-table>
          </el-collapse-item>
          <el-collapse-item name="mapping">
            <template #title>
              <span class="okb-section-name"><el-icon><Bell /></el-icon>告警映射（入口）</span>
              <span class="muted">{{ listMapping?.total ?? '—' }} 条</span>
            </template>
            <el-table :data="listMapping?.rows ?? []" size="small" class="task-table" row-key="id">
              <el-table-column prop="alert_signature" label="告警 signature" min-width="200" show-overflow-tooltip />
              <el-table-column label="候选异常" min-width="180">
                <template #default="{ row }"><span class="mono">{{ row.stable_code }}</span><div class="table-secondary">{{ row.name }}</div></template>
              </el-table-column>
              <el-table-column label="置信度" width="85">
                <template #default="{ row }">{{ row.confidence.toFixed(2) }}</template>
              </el-table-column>
              <el-table-column label="证据等级" width="120">
                <template #default="{ row }"><el-tag :type="levelTag(row.evidence_level)" size="small">{{ levelLabel(row.evidence_level) }}</el-tag></template>
              </el-table-column>
              <el-table-column label="状态" width="90">
                <template #default="{ row }"><el-tag :type="row.status === 'curated' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag></template>
              </el-table-column>
              <el-table-column label="操作" width="120" fixed="right">
                <template #default="{ row }">
                  <el-button link type="primary" size="small" @click="alertSignature = row.alert_signature; goto('okb:query'); doLookup()">lookup</el-button>
                </template>
              </el-table-column>
              <template #empty><el-empty description="暂无告警映射" :image-size="60" /></template>
            </el-table>
          </el-collapse-item>
          <el-collapse-item name="review">
            <template #title>
              <span class="okb-section-name"><el-icon><CircleCheck /></el-icon>复核队列（被否决待处理）</span>
              <span class="muted">{{ reviewEdges?.length ?? '—' }} 条</span>
            </template>
            <el-table :data="reviewEdges ?? []" size="small" class="task-table" row-key="id">
              <el-table-column label="因果（源 → 目标）" min-width="260">
                <template #default="{ row }"><span class="mono">{{ row.source_code }}</span><el-icon class="okb-arrow"><ArrowRight /></el-icon><span class="mono">{{ row.target_code }}</span></template>
              </el-table-column>
              <el-table-column label="置信度" width="90">
                <template #default="{ row }">{{ row.confidence.toFixed(2) }}</template>
              </el-table-column>
              <el-table-column label="状态" width="90">
                <template #default="{ row }"><el-tag type="info" size="small">{{ row.status }}</el-tag></template>
              </el-table-column>
              <el-table-column label="操作" width="170" fixed="right">
                <template #default="{ row }">
                  <el-button link type="success" size="small" @click="doConfirmEdge(row.id)">确认恢复</el-button>
                  <el-button link type="danger" size="small" @click="doRejectEdge(row.id)">维持否决</el-button>
                </template>
              </el-table-column>
              <template #empty><el-empty description="复核队列为空" :image-size="60" /></template>
            </el-table>
          </el-collapse-item>
        </el-collapse>
        </template>
      </section>

      <!-- 场景详情对话框 -->
      <el-dialog v-model="scenarioVisible" :title="scenarioDetail?.scenario?.name" width="860px">
        <div v-if="scenarioDetail">
          <div class="okb-scenario-head">
            <el-tag size="small">{{ domainLabel(scenarioDetail.scenario.domain) }}</el-tag>
            <span class="muted">{{ scenarioDetail.scenario.description || scenarioDetail.scenario.code }}</span>
            <el-button size="small" type="primary" plain :loading="explainLoading"
              style="margin-left:auto" @click="runScenarioExplain">AI 解释（缺什么/可能的问题）</el-button>
          </div>
          <!-- AI 解释：流式三段作答（这是什么场景/还缺什么/可能的问题），只读辅助不回写 -->
          <div v-if="explainAnswer || explainReasoning || explainLoading" class="okb-explain">
            <el-collapse v-if="explainReasoning">
              <el-collapse-item :title="`思考过程（${explainReasoning.length} 字）`">
                <div class="okb-explain-reasoning">{{ explainReasoning }}</div>
              </el-collapse-item>
            </el-collapse>
            <div class="okb-explain-answer">{{ explainAnswer }}<span v-if="explainLoading" class="okb-explain-cursor" /></div>
          </div>
          <el-alert v-if="explainError" :title="explainError" type="warning" :closable="false" style="margin:8px 0" />
          <template v-if="scenarioDetail.edges.length">
            <div class="okb-section-name" style="margin:12px 0 6px">节点关系图（{{ scenarioDetail.edges.length }} 条关系）</div>
            <div ref="scenarioGraphEl" class="okb-scenario-graph" />
            <div class="muted okb-scenario-graph-legend">
              展示已收录的规则，不代表本次故障满足条件。症状表现指候选可能出现的现象，并非因果传播 · 紫虚线 = 同事件 · 橙点线 = 同族对比 · 半透明 = 草稿
            </div>
          </template>
          <p v-else class="muted">场景内没有已建关系。可查看下方节点；同属一个场景不表示彼此存在因果。</p>
          <div class="okb-section-name" style="margin:12px 0 6px">异常节点（{{ scenarioDetail.nodes.length }}）</div>
          <el-table :data="scenarioDetail.nodes" size="small" class="task-table" row-key="id">
            <el-table-column prop="stable_code" label="异常编码" min-width="220" show-overflow-tooltip />
            <el-table-column prop="name" label="名称" min-width="140" />
            <el-table-column label="状态" width="90">
              <template #default="{ row }"><el-tag :type="row.status === 'curated' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column label="操作" width="130" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="goto('okb:query', row.stable_code, true)">trace</el-button>
                <el-button link size="small" @click="doEvidence(row.stable_code)">证据</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div v-if="scenarioDetail.edges.length" class="okb-section-name" style="margin:14px 0 6px">场景内关系（{{ scenarioDetail.edges.length }}）</div>
          <el-table v-if="scenarioDetail.edges.length" :data="scenarioDetail.edges" size="small" class="task-table" row-key="id">
            <el-table-column label="关系与待验证条件" min-width="310">
              <template #default="{ row }">
                <div>
                  {{ scenarioNodeNames.get(row.source_code) || row.source_code }}
                  <span class="muted">{{ scenarioRelation(row.edge_kind, row.edge_type) }}</span>
                  {{ scenarioNodeNames.get(row.target_code) || row.target_code }}
                </div>
                <details class="okb-rule-checks">
                  <summary>待验证条件（{{ row.conditions?.length ?? 0 }}）</summary>
                  <div class="mono muted">{{ row.source_code }} · {{ row.target_code }}</div>
                  <ul v-if="row.conditions?.length">
                    <li v-for="(condition, i) in row.conditions" :key="i">
                      {{ formatRuleCondition(condition) }}
                      <code v-if="condition.label || pingFactLabels.has(condition.fact_key)" class="muted">{{ condition.fact_key }}</code>
                    </li>
                  </ul>
                  <span v-else class="muted">规则未列出验证条件</span>
                </details>
              </template>
            </el-table-column>
            <el-table-column label="类型" width="95">
              <template #default="{ row }">
                <el-tag v-if="row.edge_kind && row.edge_kind !== 'causal'" :type="row.edge_kind === 'same_event' ? 'warning' : 'danger'" size="small">{{ edgeKindLabel(row.edge_kind) }}</el-tag>
                <el-tag v-else :type="row.edge_type === 'mitigate' ? '' : row.edge_type === 'indicate' ? 'info' : 'primary'" size="small">{{ edgeTypeLabel(row.edge_type) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="证据等级" width="110">
              <template #default="{ row }"><el-tag :type="levelTag(row.evidence_level)" size="small">{{ levelLabel(row.evidence_level) }}</el-tag></template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }"><el-tag :type="row.status === 'curated' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column label="操作" width="170" fixed="right">
              <template #default="{ row }">
                <el-button link size="small" @click="doEvidence(row.id)">证据</el-button>
                <el-button link type="success" size="small" @click="doConfirmEdge(row.id)">确认</el-button>
                <el-button link type="danger" size="small" @click="doRejectEdge(row.id)">否决</el-button>
                <el-button link size="small" @click="report.edgeId = row.id; goto('okb:report')">反馈</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-dialog>
    </template>

    <!-- 故障类型（全字段暴露 + 字段释义，2026-11-23 切片） -->
    <template v-else-if="page === 'okb:anomalies'">
      <section class="panel">
        <div class="panel-title">
          <div><h2>故障类型（异常节点）</h2><span class="muted">GET /api/v1/anomalies 全字段直出 · 空值以"—"占位</span></div>
          <div class="okb-toolbar">
            <el-input v-model="anomalyFilter.q" placeholder="搜索稳定码 / 名称" clearable class="okb-search" @keyup.enter="loadAnomalyTypes" />
            <el-select v-model="anomalyFilter.domain" placeholder="全部领域" clearable class="okb-select" @change="loadAnomalyTypes">
              <el-option v-for="d in anomalyDomainOptions" :key="d" :label="domainLabel(d)" :value="d" />
            </el-select>
            <el-select v-model="anomalyFilter.status" placeholder="全部状态" clearable class="okb-select" @change="loadAnomalyTypes">
              <el-option label="curated" value="curated" /><el-option label="draft" value="draft" />
            </el-select>
            <el-button type="primary" :icon="Refresh" :loading="loading.anomalies" @click="loadAnomalyTypes">刷新</el-button>
            <el-tag type="info" size="small">{{ anomalyTypes?.total ?? '—' }} 条</el-tag>
          </div>
        </div>

        <!-- 字段释义（防遗忘参考：与 v2.1 模型字段一一对应） -->
        <el-collapse v-model="anomalyGlossaryOpen" class="okb-anomaly-glossary">
          <el-collapse-item name="glossary" title="字段说明（防遗忘参考）">
            <div class="glossary-grid">
              <div v-for="g in ANOMALY_GLOSSARY" :key="g.field" class="glossary-item">
                <span class="mono glossary-field">{{ g.field }}</span>
                <span class="glossary-name">{{ g.name }}</span>
                <span class="muted glossary-desc">{{ g.desc }}</span>
              </div>
            </div>
          </el-collapse-item>
        </el-collapse>

        <el-table :data="anomalyTypes?.rows ?? []" size="small" class="task-table" row-key="id">
          <el-table-column label="稳定码" min-width="210" show-overflow-tooltip>
            <template #default="{ row }"><span class="mono">{{ row.stable_code || '—' }}</span></template>
          </el-table-column>
          <el-table-column label="名称" min-width="130">
            <template #default="{ row }">{{ row.name || '—' }}</template>
          </el-table-column>
          <el-table-column label="类别" width="90">
            <template #default="{ row }">{{ row.category || '—' }}</template>
          </el-table-column>
          <el-table-column label="领域" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.domain" size="small" :color="DOMAIN_COLORS[row.domain] ?? DOMAIN_COLORS.other"
                style="color:#fff;border:none">{{ domainLabel(row.domain) }}</el-tag>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="线上等级" width="90">
            <template #default="{ row }">
              <el-tag v-if="row.severity_online" size="small" :type="sevTone(row.severity_online)">{{ row.severity_online }}</el-tag>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="字典等级" width="90">
            <template #default="{ row }">{{ row.severity_dict || '—' }}</template>
          </el-table-column>
          <el-table-column label="节点类型" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.node_kind" size="small" :type="row.node_kind === 'aggregate' ? 'warning' : 'info'">
                {{ NODE_KIND_LABELS[row.node_kind] ?? row.node_kind }}
              </el-tag>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="处置时钟" width="90">
            <template #default="{ row }">{{ CLOCK_LABELS[row.clock_hint] || row.clock_hint || '—' }}</template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }"><el-tag :type="row.status === 'curated' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag></template>
          </el-table-column>
          <el-table-column label="更新时间" min-width="150">
            <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="goto('okb:query', row.stable_code, true)">trace</el-button>
              <el-button link size="small" @click="doEvidence(row.stable_code)">证据</el-button>
            </template>
          </el-table-column>
        </el-table>
      </section>
    </template>

    <!-- 知识图谱 -->
    <section v-else-if="page === 'okb:graph'" class="panel">
      <div class="panel-title">
        <div><h2>故障因果图</h2><span class="muted">节点色 = 领域 · 大小 = 线上等级 · 实线箭头 = 因果传播（按证据色）· 紫虚线双向 = 同事件 · 橙点线 = 同族 · 青虚线 = 处置 · 半透明 = 草稿</span></div>
        <div class="okb-toolbar">
          <el-select v-model="graphDomainFilter" placeholder="全部领域" clearable class="okb-select">
            <el-option v-for="d in graphDomainOptions" :key="d" :label="domainLabel(d)" :value="d" />
          </el-select>
          <el-checkbox v-model="graphIncludeDraft">显示草稿边</el-checkbox>
          <el-button type="primary" :icon="Refresh" :loading="loading.graph" @click="doGraph">加载图谱</el-button>
        </div>
      </div>
      <div v-show="graphLoaded" ref="graphContainer" class="okb-graph-area" />
      <el-empty v-if="graphEmpty" description="图中没有节点，请先在「提取数据 → 资料摄取」入库工单" :image-size="96" />
      <div v-if="graphLegend.length" class="topology-legend">
        <span v-for="item in graphLegend" :key="item.label"><i :style="{ background: item.color }" />{{ item.label }}</span>
      </div>
      <el-alert v-if="graphDraftHiddenCount > 0" type="info" :closable="false" class="spaced"
        :title="`有 ${graphDraftHiddenCount} 个节点当前仅通过未审核（草稿）边关联，图中以虚线空心圈标注`"
        description="这些知识已入库但尚未通过印证或人工审核，不参与正式 trace。勾选「显示草稿边」可查看其关联。" />
      <el-dialog v-model="nodeDialogVisible" :title="nodeDialogNode?.name" width="560px">
        <p class="dialog-intro">{{ nodeDialogNode?.stable_code }}（{{ nodeDialogNode?.status }}）</p>
        <div class="drawer-actions">
          <el-button type="primary" size="small" @click="goto('okb:query', nodeDialogNode!.stable_code, true)">从该异常 trace</el-button>
          <el-button size="small" @click="doEvidence(nodeDialogNode!.stable_code)">查看证据</el-button>
          <el-button size="small" :loading="loading.mitigations" @click="doMitigations(nodeDialogNode!.stable_code)">处置建议</el-button>
          <el-button size="small" :loading="loading.indications" @click="doIndications(nodeDialogNode!.stable_code, 'incoming')">症状反查</el-button>
        </div>
        <div v-if="mitigations.length" class="okb-mitigations">
          <div class="muted okb-mitigations-title">缓解该异常的处置手段（mitigate 边）</div>
          <div v-for="m in mitigations" :key="m.edge_id" class="okb-mitigation-row">
            <span class="okb-hop-name">{{ m.mitigation_name }}</span>
            <el-tag v-if="m.via_root_cause" type="warning" size="small">根因为 {{ m.via_root_cause }} 时</el-tag>
            <el-tag :type="levelTag(m.evidence_level)" size="small">{{ levelLabel(m.evidence_level) }}</el-tag>
            <span class="muted">置信度 {{ m.confidence.toFixed(2) }} · 印证 {{ m.case_support_count }} 工单</span>
          </div>
        </div>
        <div v-if="indications.length" class="okb-mitigations">
          <div class="muted okb-mitigations-title">该症状可能指示的根因（indicate 反查）</div>
          <div v-for="ind in indications" :key="ind.edge_id" class="okb-mitigation-row">
            <el-tag :type="levelTag(ind.evidence_level)" size="small">{{ levelLabel(ind.evidence_level) }}</el-tag>
            <span class="okb-hop-name">{{ ind.other_name }}</span>
            <span class="muted mono">{{ ind.other_code }}</span>
            <el-button link type="primary" size="small" @click="goto('okb:query', ind.other_code, true)">trace</el-button>
          </div>
        </div>
      </el-dialog>
    </section>

    <!-- 图谱查询 -->
    <template v-else-if="page === 'okb:query'">
      <section class="panel">
        <div class="panel-title">
          <div><h2>告警入口 lookup</h2><span class="muted">按告警 signature 检索候选异常</span></div>
        </div>
        <div class="okb-toolbar okb-toolbar-row">
          <el-input v-model="alertSignature" placeholder="告警 signature，如 ALERT_GPU_ECC" clearable class="okb-search-lg" @keyup.enter="doLookup">
            <template #prepend>signature</template>
          </el-input>
          <el-checkbox v-model="traceIncludeDraft">含草稿</el-checkbox>
          <el-button type="primary" :loading="loading.lookup" @click="doLookup">查询候选异常</el-button>
        </div>
        <el-table v-if="lookup" :data="lookup.candidates" size="small" class="task-table" row-key="anomaly_id">
          <el-table-column prop="stable_code" label="异常编码" min-width="200" show-overflow-tooltip />
          <el-table-column prop="name" label="名称" min-width="140" />
          <el-table-column label="置信度" width="90">
            <template #default="{ row }">{{ row.confidence.toFixed(2) }}</template>
          </el-table-column>
          <el-table-column label="证据等级" width="120">
            <template #default="{ row }"><el-tag :type="levelTag(row.evidence_level)" size="small">{{ levelLabel(row.evidence_level) }}</el-tag></template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }"><el-tag :type="row.status === 'curated' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag></template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="traceCode = row.stable_code; doTrace()">trace</el-button>
              <el-button link size="small" @click="doEvidence(row.stable_code)">证据</el-button>
            </template>
          </el-table-column>
          <template #empty><el-empty description="该告警暂无候选异常（可能均为草稿，勾选含草稿后重试）" :image-size="60" /></template>
        </el-table>
      </section>
      <section class="panel spaced">
        <div class="panel-title">
          <div><h2>因果链遍历 trace</h2><span class="muted">多跳候选根因链 · 每跳带条件求值与证据等级</span></div>
        </div>
        <div class="okb-toolbar okb-toolbar-row">
          <el-input v-model="traceCode" placeholder="异常 stable_code，如 gpu.ecc.error" clearable class="okb-search-lg" @keyup.enter="doTrace">
            <template #prepend>anomaly</template>
          </el-input>
          <el-input-number v-model="traceHops" :min="1" :max="5" />
          <el-button type="primary" :loading="loading.trace" @click="doTrace">遍历候选链</el-button>
        </div>
        <el-empty v-if="trace && trace.chains.length === 0" description="无候选链（可能均为草稿，勾选含草稿后重试）" :image-size="80" />
        <div v-for="(chain, i) in trace?.chains ?? []" :key="i" class="okb-chain">
          <div class="okb-chain-head">
            <el-tag :type="chain.fully_curated ? 'success' : 'warning'" size="small">
              {{ chain.fully_curated ? '逐跳已核' : '含未审核跳' }}
            </el-tag>
            <span class="muted">{{ chain.hops.length }} 跳 · 最小置信度 {{ chain.min_confidence.toFixed(2) }}</span>
          </div>
          <div class="okb-chain-hops">
            <template v-for="(hop, j) in chain.hops" :key="hop.edge_id">
              <span class="okb-hop" :class="hopClass(hop)">
                <span class="okb-hop-name">{{ hop.target_name }}</span>
                <span class="okb-hop-eval">{{ evalSummary(hop) }}</span>
              </span>
              <el-icon v-if="j < chain.hops.length - 1" class="okb-arrow"><ArrowRight /></el-icon>
            </template>
            <el-button link type="primary" size="small" @click="doEvidence(chain.hops[chain.hops.length - 1].edge_id)">边证据</el-button>
            <el-button link size="small" @click="chainMitigations(chain)">处置</el-button>
          </div>
          <div v-if="chain.combined_note" class="okb-chain-note">{{ chain.combined_note }}</div>
        </div>
      </section>
    </template>

    <!-- 复核队列 -->
    <section v-else-if="page === 'okb:review'" class="panel">
      <div class="panel-title">
        <div><h2>复核队列</h2><span class="muted">被否决降级后待人工复核的因果边</span></div>
        <el-button type="primary" :icon="Refresh" :loading="loading.review" @click="doReviewQueue">刷新队列</el-button>
      </div>
      <el-table :data="reviewEdges ?? []" size="small" class="task-table" row-key="id">
        <el-table-column label="因果（源 → 目标）" min-width="260">
          <template #default="{ row }"><span class="mono">{{ row.source_code }}</span><el-icon class="okb-arrow"><ArrowRight /></el-icon><span class="mono">{{ row.target_code }}</span></template>
        </el-table-column>
        <el-table-column label="置信度" width="90">
          <template #default="{ row }">{{ row.confidence.toFixed(2) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }"><el-tag type="info" size="small">{{ row.status }}</el-tag></template>
        </el-table-column>
        <el-table-column label="操作" width="170" fixed="right">
          <template #default="{ row }">
            <el-button link type="success" size="small" @click="doConfirmEdge(row.id)">确认恢复</el-button>
            <el-button link type="danger" size="small" @click="doRejectEdge(row.id)">维持否决</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="复核队列为空" :image-size="80" /></template>
      </el-table>
    </section>

    <!-- 资料摄取 -->
    <section v-else-if="page === 'okb:ingest'" class="panel">
      <div class="panel-title">
        <div><h2>资料摄取</h2><span class="muted">脱敏工单 / 厂商文档 / 专家经验入库 → 提取候选知识；独立工单印证 ≥2 自动升 curated</span></div>
      </div>
      <el-form label-width="90px" class="okb-form" @submit.prevent>
        <el-form-item label="数据源">
          <el-select v-model="ingest.kind" class="okb-select">
            <el-option label="脱敏工单 / 复盘" value="internal_case" />
            <el-option label="厂商文档" value="vendor_doc" />
            <el-option label="专家经验" value="expert_input" />
          </el-select>
        </el-form-item>
        <el-form-item label="标题">
          <el-input v-model="ingest.title" placeholder="如 工单-2026-001 GPU ECC 复盘" />
        </el-form-item>
        <el-form-item label="正文">
          <el-input v-model="ingest.content" type="textarea" :rows="10"
            placeholder="脱敏后的工单/文档正文。当前开发提取器按 JSON 标记片段识别：&#10;{&quot;anomaly&quot;: &quot;gpu.ecc.error&quot;, &quot;name&quot;: &quot;GPU ECC 错误&quot;, &quot;code&quot;: &quot;gpu.ecc.error&quot;, &quot;alert&quot;: &quot;ALERT_GPU_ECC&quot;}&#10;{&quot;source&quot;: &quot;gpu.ecc.error&quot;, &quot;target&quot;: &quot;gpu.link.degrade&quot;}&#10;含 IP / 手机号 / 凭据等内容会被脱敏门禁拒绝（422）。" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading.ingest" @click="doIngest">摄取入库</el-button>
          <span v-if="ingestResult" class="okb-success">
            新增 {{ ingestResult.new_anomalies }} 异常 / {{ ingestResult.new_rules }} 因果边 / {{ ingestResult.new_mappings }} 告警映射<template v-if="ingestResult.curated_rules">，{{ ingestResult.curated_rules }} 边自动升 curated</template>
          </span>
        </el-form-item>
      </el-form>
    </section>

    <!-- 诊断反馈 -->
    <section v-else-if="page === 'okb:report'" class="panel">
      <div class="panel-title">
        <div><h2>诊断反馈</h2><span class="muted">上报诊断使用的边与最终判定：确认 +0.05 置信度，否决降级入复核；同一诊断引用幂等</span></div>
      </div>
      <el-form label-width="110px" class="okb-form" @submit.prevent>
        <el-form-item label="诊断引用">
          <el-input v-model="report.diagnosisRef" placeholder="本次诊断唯一引用（幂等键），如 diag-2026-001" />
        </el-form-item>
        <el-form-item label="因果边 ID">
          <el-input v-model="report.edgeId" placeholder="trace 结果或知识清单中的边 ID" />
        </el-form-item>
        <el-form-item label="判定">
          <el-radio-group v-model="report.verdict">
            <el-radio value="confirmed">确认（置信度 +0.05）</el-radio>
            <el-radio value="rejected">否决（降级入复核队列）</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="report.notes" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading.report" @click="doReport">上报反馈</el-button>
          <span v-if="reportResult" class="okb-success">
            {{ reportResult.recorded ? `已记录：置信度 ${reportResult.new_confidence.toFixed(2)}，状态 ${reportResult.new_status}` : '重复上报：幂等忽略' }}
          </span>
        </el-form-item>
      </el-form>
    </section>

    <!-- 证据回链对话框（各页共用） -->
    <el-dialog v-model="evidenceVisible" title="证据回链" width="720px">
      <div v-if="evidence" class="drawer-heading okb-evidence-head">
        <span class="muted">实体 {{ evidence.entity_type }} / {{ evidence.entity_id }}</span>
        <el-tag size="small">revision {{ evidence.revision_id?.slice(0, 8) }}</el-tag>
      </div>
      <el-empty v-if="evidence && evidence.items.length === 0" description="无证据" :image-size="60" />
      <div v-for="item in evidence?.items ?? []" :key="item.evidence_id" class="okb-evidence-item">
        <div class="okb-evidence-meta">
          <el-tag :type="levelTag(item.level)" size="small">{{ levelLabel(item.level) }}</el-tag>
          <span v-if="item.source_kind" class="muted">{{ sourceLabel(item.source_kind) }}</span>
          <span class="muted">{{ item.created_by === 'model' ? '模型提取' : '专家' }}</span>
        </div>
        <div class="table-secondary">{{ item.summary }}</div>
        <pre class="okb-evidence-content">{{ item.content }}</pre>
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, computed, watch, nextTick, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import { Warning, Link, Bell, CircleCheck, ArrowRight, Refresh } from '@element-plus/icons-vue'
import * as echarts from 'echarts'
import { streamSse } from '../composables/useSse'
import {
  okbApi, type LookupResult, type TraceResult, type TraceChain, type EvidenceView,
  type IngestOutput, type ReportResult, type SourceKind, type Verdict, type GraphView,
  type KnowledgeList, type KnowledgeRow, type MitigationRow, type ScenarioCard, type ScenarioDetail,
  type IndicationRow, type AnomalyTypeRow, type RuleCondition,
} from '../api/okb'

// page 由 App.vue 侧边栏驱动（okb:list / okb:graph / okb:query / okb:review / okb:ingest / okb:report）
const props = defineProps<{ page: string }>()
const emit = defineEmits<{ (e: 'navigate', page: string): void }>()

const loading = reactive({ lookup: false, trace: false, ingest: false, report: false, review: false, graph: false, list: false, mitigations: false, indications: false, anomalies: false })
const connectionError = ref('')

// 统一错误提示：网络失败（fetch 抛 TypeError）标记连接错误，其余弹消息
function notifyError(err: unknown) {
  const msg = err instanceof Error ? err.message : String(err)
  if (err instanceof TypeError) connectionError.value = msg
  ElMessage.error(msg)
}

function wrap<T>(key: keyof typeof loading, fn: () => Promise<T>): Promise<T | null> {
  loading[key] = true
  connectionError.value = ''
  return fn().catch((err: unknown) => { notifyError(err); return null }).finally(() => { loading[key] = false })
}

// 跨页跳转：先记上下文再上抛导航；目标数据为响应式状态，不依赖目标页 DOM
function goto(page: string, code?: string, doTraceNow = false) {
  if (code) traceCode.value = code
  emit('navigate', page)
  if (doTraceNow) doTrace()
}

// ---------- 知识清单 ----------
const listOpen = ref<string[]>(['anomaly', 'rule', 'mapping', 'review'])
const listFilter = reactive({ q: '', status: '' })
const listFiltered = computed(() => !!(listFilter.q || listFilter.status))

function clearListFilter() {
  listFilter.q = ''
  listFilter.status = ''
  void loadAllLists()
}
const listAnomaly = ref<KnowledgeList | null>(null)
const listRule = ref<KnowledgeList | null>(null)
const listMapping = ref<KnowledgeList | null>(null)
const reviewEdges = ref<KnowledgeRow[] | null>(null)

// ---------- 故障类型（全字段，2026-11-23 切片：GET /api/v1/anomalies） ----------
const anomalyTypes = ref<{ total: number; rows: AnomalyTypeRow[] } | null>(null)
const anomalyFilter = reactive({ q: '', domain: '', status: '' })
const anomalyGlossaryOpen = ref(['glossary'])

const NODE_KIND_LABELS: Record<string, string> = {
  atomic: '原子故障', aggregate: '多因汇总态', placeholder: '监控预留位', event: '事件',
}
const CLOCK_LABELS: Record<string, string> = { seconds: '秒级', minutes: '分钟级', hours: '小时级' }

// 线上等级色：P0 最紧急
function sevTone(sev: string): 'danger' | 'warning' | 'primary' | 'info' {
  if (sev === 'P0') return 'danger'
  if (sev === 'P1') return 'warning'
  if (sev === 'P2') return 'primary'
  return 'info'
}

// 字段释义（防遗忘参考）：与 v2.1 anomaly_types 模型字段一一对应
const ANOMALY_GLOSSARY: { field: string; name: string; desc: string }[] = [
  { field: 'stable_code', name: '稳定码', desc: '三段式 域.对象.现象（如 net.port.down）；跨厂商对齐的唯一标识，厂商别名经 anomaly_aliases 归并' },
  { field: 'name', name: '名称', desc: '故障中文名' },
  { field: 'category', name: '类别', desc: '粗分类标签（如 port / psu / battery）' },
  { field: 'domain', name: '领域', desc: '按稳定码前缀推导：network 网络 / power 供电 / gpu GPU / rack 机柜 / server 服务器 / hca 高速互联 / pcie / storage 存储 / action 处置动作' },
  { field: 'severity_online', name: '线上等级', desc: 'P0-P4，P0 最高；取自线上告警样本，样本优先仲裁' },
  { field: 'severity_dict', name: '字典等级', desc: 'P1-P3，知识字典静态分级（与线上等级独立维护）' },
  { field: 'node_kind', name: '节点类型', desc: 'atomic 原子故障 / aggregate 多因汇总态（诊断需下游分解）/ placeholder 监控空白预留位 / event 事件' },
  { field: 'clock_hint', name: '处置时钟', desc: '处置窗口提示：seconds 秒级 / minutes 分钟级 / hours 小时级' },
  { field: 'status', name: '状态', desc: 'draft 草稿 → curated 已核（≥2 独立来源印证自动升级）；draft 不进诊断遍历' },
  { field: 'revision_id', name: '修订号', desc: '追加式修订历史锚点；回放当时诊断时钉住此版本' },
  { field: 'updated_at', name: '更新时间', desc: '最近一次修订时间' },
]

async function loadAnomalyTypes() {
  const res = await wrap('anomalies', () => okbApi.anomalies({
    q: anomalyFilter.q || undefined,
    domain: anomalyFilter.domain || undefined,
    status: anomalyFilter.status || undefined,
  }))
  if (res) anomalyTypes.value = res
}

// ---------- 领域（场景组织维度） ----------
// 与后端 domainFromCode 前缀推导一致；节点按领域着色与分组展示
const DOMAIN_COLORS: Record<string, string> = {
  network: '#3479df',
  power: '#e6a23c',
  gpu: '#38a078',
  rack: '#9a67ea',
  server: '#14a0a6',
  hca: '#5a9bd4',
  pcie: '#c9743a',
  storage: '#8e7cc3',
  action: '#6ea8b8',
  other: '#a0aec0',
  dci: '#d9822b',
}
// 领域筛选项：与库内实际分布一致（18090 graph 实测：dci/server/network/gpu）
const anomalyDomainOptions = ['server', 'network', 'dci', 'gpu']

const DOMAIN_LABELS: Record<string, string> = {
  network: '网络', power: '供电', gpu: 'GPU', rack: '机柜', server: '服务器',
  dci: '动环（电力·制冷·环境）',
  hca: 'HCA 网卡', pcie: 'PCIe', storage: '存储', action: '处置动作', other: '未分类',
}

function domainLabel(d: string): string {
  return DOMAIN_LABELS[d] ?? d
}

// 异常按领域分桶（保持后端返回顺序），供清单分组渲染
const anomalyByDomain = computed<Array<{ domain: string; rows: KnowledgeRow[] }>>(() => {
  const rows = listAnomaly.value?.rows ?? []
  const buckets = new Map<string, KnowledgeRow[]>()
  for (const row of rows) {
    const key = row.category || 'other'
    if (!buckets.has(key)) buckets.set(key, [])
    buckets.get(key)!.push(row)
  }
  return Array.from(buckets, ([domain, groupRows]) => ({ domain, rows: groupRows }))
})

// 图谱领域过滤（空 = 全部）
const graphDomainFilter = ref('')

async function loadAllLists() {
  loading.list = true
  connectionError.value = ''
  const params = { q: listFilter.q || undefined, status: listFilter.status || undefined, limit: 200 }
  try {
    const [a, r, m, q] = await Promise.all([
      okbApi.knowledge('anomaly', params),
      okbApi.knowledge('rule', params),
      okbApi.knowledge('mapping', params),
      okbApi.reviewQueue().catch(() => ({ edges: [] as KnowledgeRow[] })),
    ])
    listAnomaly.value = a
    listRule.value = r
    listMapping.value = m
    reviewEdges.value = q.edges
  } catch (err: unknown) {
    notifyError(err)
  } finally {
    loading.list = false
  }
}

// ---------- 场景卡片 ----------
const listView = ref<'scenarios' | 'groups'>('scenarios')
const scenarioCards = ref<ScenarioCard[] | null>(null)
const scenarioVisible = ref(false)
const scenarioDetail = ref<ScenarioDetail | null>(null)
const scenarioNodeNames = computed(() => new Map(scenarioDetail.value?.nodes.map(n => [n.stable_code, n.name])))

const pingFactLabels = new Map(Object.entries({
  same_target_device_window: '同一目标设备、同一时间窗',
  failed_ping_channel: '失败的 Ping 通道',
  port_on_probe_path: '端口位于探测路径',
  no_alternate_probe_path: '无备用探测路径',
  route_matches_probe_prefix_vrf: '路由匹配探测前缀和 VRF',
  no_alternate_probe_route: '无备用探测路由',
  switchover_impairs_channel_response: '引擎切换影响该通道应答',
  pdu_feeds_all_target_inputs: 'PDU 为目标全部电源输入供电',
  no_redundant_power: '无冗余供电',
  outband_shares_target_power_domain: '带外通道与目标共用供电域',
}))

function formatRuleCondition({ fact_key, label, op, value }: RuleCondition): string {
  const displayName = label || pingFactLabels.get(fact_key)
  let expected = typeof value === 'string' ? value : JSON.stringify(value)
  if (fact_key === 'failed_ping_channel') {
    if (value === 'inband') expected = '带内（inband）'
    if (value === 'outband') expected = '带外（outband）'
  } else if (displayName && value === 'yes') {
    expected = '是'
  }
  return `${displayName ?? fact_key} ${op === 'eq' ? '=' : op} ${expected}`
}

function edgeHealth(card: ScenarioCard): number {
  return card.edge_count === 0 ? 0 : Math.round((card.curated_edges / card.edge_count) * 100)
}

async function loadScenarioCards() {
  const res = await wrap('list', () => okbApi.scenarioCards())
  if (res) scenarioCards.value = res.scenarios
}

async function doScenarioDetail(code: string) {
  const detail = await wrap('list', () => okbApi.scenarioDetail(code))
  if (detail) {
    scenarioDetail.value = detail
    scenarioVisible.value = true
    explainReasoning.value = ''  // 换场景清旧解释
    explainAnswer.value = ''
    explainError.value = ''
  }
}

// ---------- 场景 AI 解释（只读辅助：LLM 三段作答，不回写 OKB） ----------
const explainLoading = ref(false)
const explainReasoning = ref('')
const explainAnswer = ref('')
const explainError = ref('')

async function runScenarioExplain() {
  const d = scenarioDetail.value
  if (!d || explainLoading.value) return
  explainLoading.value = true
  explainReasoning.value = ''
  explainAnswer.value = ''
  explainError.value = ''
  try {
    // 场景详情注入（诊断对话同款纪律：LLM 不自由遍历图，上下文显式给）
    await streamSse('/api/diagnosis/okb/explain/stream', {
      scenario: d.scenario, nodes: d.nodes, edges: d.edges,
    }, (evName, payload) => {
      if (evName === 'reasoning_delta') {
        explainReasoning.value += String(payload.delta)
      } else if (evName === 'answer_delta') {
        explainAnswer.value += String(payload.delta)
      } else if (evName === 'error') {
        throw new Error(String(payload.message))
      }
    })
  } catch (e) {
    explainError.value = e instanceof Error ? e.message : String(e)
  } finally {
    explainLoading.value = false
  }
}

// 场景关系图展示已收录的规则（draft + curated），不对条件求值；
// 非因果边（same_event/same_family）以关联样式画出不入传播方向。
const scenarioGraphEl = ref<HTMLDivElement | null>(null)
let scenarioChart: echarts.ECharts | null = null

function scenarioRelation(kind?: string, type?: string): string {
  if (kind === 'same_family' || kind === 'same_event') return '↔'
  return type === 'indicate' ? '可能表现为' : '→'
}

function edgeKindLabel(kind?: string): string {
  return ({ same_event: '同事件', same_family: '同族' } as Record<string, string>)[kind ?? ''] ?? kind ?? ''
}

// 节点大小按线上等级编码（P0/P1 最大，未分级用默认）
function severitySize(sev?: string): number {
  return ({ P0: 42, P1: 38, P2: 34, P3: 30, P4: 26 } as Record<string, number>)[sev ?? ''] ?? 32
}

watch(scenarioVisible, async visible => {
  if (!visible) {
    scenarioChart?.dispose()
    scenarioChart = null
    return
  }
  if (!scenarioDetail.value) return
  await nextTick()
  renderScenarioGraph()
})

function renderScenarioGraph() {
  const detail = scenarioDetail.value
  if (!detail || !scenarioGraphEl.value) return
  if (scenarioChart && scenarioChart.isDisposed()) scenarioChart = null
  if (!scenarioChart) scenarioChart = echarts.init(scenarioGraphEl.value)
  const nodes = detail.nodes.map(n => {
    const domain = n.domain || n.category || 'other'
    return {
      id: n.stable_code, name: n.name ?? n.stable_code, stable_code: n.stable_code,
      domain, severity_online: n.severity_online, node_kind: n.node_kind,
      clock_hint: n.clock_hint, status: n.status,
      symbolSize: severitySize(n.severity_online),
      itemStyle: {
        color: DOMAIN_COLORS[domain] ?? DOMAIN_COLORS.other,
        opacity: n.status === 'curated' ? 1 : 0.45,
      },
    }
  })
  const edges = detail.edges.map(e => {
    const kind = e.edge_kind ?? 'causal'
    // causal 沿用证据色实线箭头；same_event 紫虚线双向；same_family 橙点线无向
    const lineStyle = kind === 'same_event'
      ? { color: '#8e7cc3', width: 1.5, type: 'dashed' as const, curveness: 0.15 }
      : kind === 'same_family'
        ? { color: '#d79b35', width: 1.5, type: 'dotted' as const, curveness: 0.15 }
        : edgeLine({ edge_type: e.edge_type, status: e.status, evidence_level: e.evidence_level ?? 'inferred', confidence: e.confidence ?? 0.5 })
    const symbol = kind === 'same_event'
      ? ['arrow', 'arrow']
      : kind === 'same_family' ? ['none', 'none'] : ['none', 'arrow']
    return {
      source: e.source_code, target: e.target_code, edge_kind: kind, edge_type: e.edge_type,
      evidence_level: e.evidence_level, confidence: e.confidence, status: e.status,
      lineStyle, symbol,
    }
  })
  scenarioChart.setOption({
    tooltip: {
      formatter: (params: { dataType: string; data: Record<string, unknown> }) => {
        const d = params.data
        if (params.dataType === 'edge') {
          const kind = d.edge_kind === 'same_event' ? '同事件（两侧观测）'
            : d.edge_kind === 'same_family' ? '同族对比' : edgeTypeLabel(d.edge_type as string)
          const relation = scenarioRelation(d.edge_kind as string, d.edge_type as string)
          return `<b>${d.source} ${relation} ${d.target}</b><br/>关系：${kind} · 证据：${d.evidence_level} · 置信度 ${Number(d.confidence).toFixed(2)}<br/>状态：${d.status}`
        }
        const sev = d.severity_online ? ` · 线上等级 ${d.severity_online}` : ''
        const clock = d.clock_hint ? ` · 处置时钟 ${d.clock_hint}` : ''
        const nk = d.node_kind && d.node_kind !== 'atomic' ? ` · 类型 ${d.node_kind}` : ''
        return `<b>${d.name}</b><br/>${d.stable_code}<br/>状态：${d.status}${sev}${nk}${clock}`
      },
    },
    series: [{
      type: 'graph', layout: 'force', roam: true, draggable: true,
      force: { repulsion: 300, edgeLength: [80, 160], gravity: 0.1 },
      label: { show: true, position: 'right', fontSize: 11, formatter: (p: { data: { name: string } }) => p.data.name },
      data: nodes,
      edges,
      emphasis: { focus: 'adjacency' },
    }],
  })
}

// ---------- 查询 ----------
const alertSignature = ref('')
const traceCode = ref('')
const traceHops = ref(3)
const traceIncludeDraft = ref(false)
const lookup = ref<LookupResult | null>(null)
const trace = ref<TraceResult | null>(null)

async function doLookup() {
  if (!alertSignature.value.trim()) return void ElMessage.warning('请输入告警 signature')
  lookup.value = await wrap('lookup', () => okbApi.lookup(alertSignature.value.trim(), traceIncludeDraft.value))
}

async function doTrace() {
  if (!traceCode.value.trim()) return void ElMessage.warning('请输入异常 stable_code')
  trace.value = await wrap('trace', () => okbApi.trace(traceCode.value.trim(), traceHops.value, traceIncludeDraft.value))
}

// ---------- 证据 ----------
const evidenceVisible = ref(false)
const evidence = ref<EvidenceView | null>(null)

async function doEvidence(ref: string) {
  const view = await wrap('trace', () => okbApi.evidence(ref))
  if (view) { evidence.value = view; evidenceVisible.value = true }
}

// ---------- 图谱 ----------
const graphContainer = ref<HTMLDivElement>()
const graphIncludeDraft = ref(false)
const graphLoaded = ref(false)
const graphEmpty = ref(false)
const graphLegend = ref<Array<{ label: string; color: string }>>([])
const graphDraftHiddenCount = ref(0)
const nodeDialogVisible = ref(false)
const nodeDialogNode = ref<GraphView['nodes'][number] | null>(null)
let chart: echarts.ECharts | null = null

const LEVEL_COLORS: Record<string, string> = {
  case_verified: '#38a078',
  runtime_verified: '#4f9ee8',
  doc_explicit: '#d79b35',
  inferred: '#8b98aa',
  expert_only: '#8e7cc3',
}

// 边类型视觉编码：trigger 实线（按证据等级着色）、mitigate 青色粗虚线、indicate 灰点线
const EDGE_STYLES: Record<string, { color: string; type: 'solid' | 'dashed' | 'dotted'; widthBoost: number }> = {
  trigger: { color: '', type: 'solid', widthBoost: 0 },
  mitigate: { color: '#14a0a6', type: 'dashed', widthBoost: 1 },
  indicate: { color: '#aeb9c9', type: 'dotted', widthBoost: 0 },
  prevent: { color: '#8e7cc3', type: 'dotted', widthBoost: 1 },
}

function edgeTypeLabel(t?: string): string {
  return ({ trigger: '因果传播', indicate: '症状表现', mitigate: '处置手段', prevent: '预防措施' } as Record<string, string>)[t ?? 'trigger'] ?? t ?? '因果传播'
}

// v2.1 非因果边视觉编码：same_event 紫虚线（两侧观测）· same_family 橙点线（同族对比）
const RELATION_COLORS: Record<string, string> = {
  same_event: '#8e7cc3',
  same_family: '#d79b35',
}

function edgeLine(e: { edge_kind?: string; edge_type?: string; status: string; evidence_level: string; confidence: number }) {
  // 非因果关联：固定关联样式，不按证据/置信度编码（语义是"关联"而非"传播"）
  if (e.edge_kind && e.edge_kind !== 'causal') {
    return {
      color: RELATION_COLORS[e.edge_kind] ?? '#8b98aa',
      width: 1.5,
      type: e.edge_kind === 'same_event' ? ('dashed' as const) : ('dotted' as const),
      curveness: 0.15,
    }
  }
  const base = EDGE_STYLES[e.edge_type ?? 'trigger'] ?? EDGE_STYLES.trigger
  const color = base.color || LEVEL_COLORS[e.evidence_level] || '#8b98aa'
  return {
    color,
    width: 1 + Math.round(e.confidence * 3) + (base.widthBoost ?? 0),
    type: e.status === 'curated' ? base.type : 'dashed',
    curveness: 0.15,
  }
}

// v2.1 边箭头：causal 单向传播；same_event 双向（互为对端）；same_family 无向对比
function edgeSymbol(kind?: string): [string, string] {
  if (kind === 'same_event') return ['arrow', 'arrow']
  if (kind === 'same_family') return ['none', 'none']
  return ['none', 'arrow']
}

const lastGraphView = ref<GraphView | null>(null) // 缓存图数据：领域过滤切换时无需重新请求

// 图中出现的领域选项（动态）
const graphDomainOptions = computed<string[]>(() => {
  const view = lastGraphView.value
  if (!view) return []
  return Array.from(new Set(view.nodes.map(n => n.domain || n.category || 'other')))
})

async function doGraph() {
  const view = await wrap('graph', () => okbApi.graph())
  if (!view) return
  lastGraphView.value = view
  graphEmpty.value = view.nodes.length === 0
  if (graphEmpty.value) return
  graphLoaded.value = true
  // v-show 已挂载容器；等 DOM 更新完成后初始化 echarts 并渲染
  await nextTick()
  renderGraph(view)
}

function ensureChart(): echarts.ECharts | null {
  if (!graphContainer.value) return null
  if (chart && chart.isDisposed()) chart = null
  if (!chart) chart = echarts.init(graphContainer.value)
  return chart
}

function renderGraph(view: GraphView) {
  const instance = ensureChart()
  if (!instance) return
  // 领域过滤：选中领域时只保留该领域节点及其关联边
  const domain = graphDomainFilter.value
  const filteredNodes = domain
    ? view.nodes.filter(n => (n.domain || n.category || 'other') === domain)
    : view.nodes
  const nodeIds = new Set(filteredNodes.map(n => n.stable_code))
  const visibleEdges = view.edges
    .filter(e => (graphIncludeDraft.value || e.status === 'curated')
      && (!domain || (nodeIds.has(e.source) && nodeIds.has(e.target))))
  const presentLevels = new Set(visibleEdges.filter(e => e.edge_type === 'trigger').map(e => e.evidence_level))
  const presentTypes = new Set(visibleEdges.map(e => e.edge_type ?? 'trigger'))
  const presentDomains = new Set(filteredNodes.map(n => n.domain || n.category || 'other'))
  graphLegend.value = Array.from(presentDomains).map(d => ({
    label: domainLabel(d), color: DOMAIN_COLORS[d] ?? DOMAIN_COLORS.other,
  }))
  graphLegend.value = graphLegend.value.concat(Array.from(presentLevels).map(level => ({
    label: levelLabel(level), color: LEVEL_COLORS[level] || '#8b98aa',
  })))
  for (const t of presentTypes) {
    if (t !== 'trigger') {
      const style = EDGE_STYLES[t]
      if (style?.color) graphLegend.value.push({ label: edgeTypeLabel(t), color: style.color })
    }
  }
  // v2.1 非因果关联图例（紫虚线同事件 / 橙点线同族）
  for (const k of Array.from(new Set(visibleEdges.map(e => e.edge_kind ?? 'causal')))) {
    if (k !== 'causal') graphLegend.value.push({ label: k === 'same_event' ? '同事件（两侧观测）' : '同族对比', color: RELATION_COLORS[k] ?? '#8b98aa' })
  }
  // 因草稿边被过滤而孤立的节点：提示而非隐藏（用户需要知道知识存在、只是未审核）
  const draftOnlyIds = new Set<string>()
  if (!graphIncludeDraft.value) {
    const connected = new Set<string>()
    view.edges.filter(e => e.status === 'curated').forEach(e => { connected.add(e.source); connected.add(e.target) })
    view.nodes.forEach(n => {
      const hasDraftEdge = view.edges.some(e => e.status !== 'curated' && (e.source === n.stable_code || e.target === n.stable_code))
      if (!connected.has(n.stable_code) && hasDraftEdge) draftOnlyIds.add(n.stable_code)
    })
  }
  graphDraftHiddenCount.value = draftOnlyIds.size
  instance.setOption({
    tooltip: {
      formatter: (params: { dataType: string; data: Record<string, unknown> }) => {
        const d = params.data
        if (params.dataType === 'edge') {
          const kind = d.edge_kind === 'same_event' ? '同事件（两侧观测）'
            : d.edge_kind === 'same_family' ? '同族对比' : edgeTypeLabel(d.edge_type as string)
          const arrow = d.edge_kind === 'same_event' ? '↔' : '→'
          return `<b>${d.source} ${arrow} ${d.target}</b><br/>关系：${kind} · 证据：${d.evidence_level} · 置信度 ${Number(d.confidence).toFixed(2)}<br/>状态：${d.status} · 印证 ${d.case_support_count} 工单`
        }
        const isolated = d.draft_only ? '<br/><span style="color:#b26205">存在未审核（草稿）关联边，勾选「显示草稿边」可见</span>' : ''
        const sev = d.severity_online ? `<br/>线上等级：${d.severity_online}` : ''
        const nk = d.node_kind && d.node_kind !== 'atomic' ? `<br/>节点类型：${d.node_kind}` : ''
        return `<b>${d.name}</b><br/>${d.stable_code}<br/>状态：${d.status}${sev}${nk}${isolated}`
      },
    },
    series: [{
      type: 'graph', layout: 'force', roam: true, draggable: true,
      force: { repulsion: 320, edgeLength: [90, 180], gravity: 0.08 },
      label: { show: true, position: 'right', fontSize: 11, formatter: (p: { data: { name: string } }) => p.data.name },
      data: filteredNodes.map(n => {
        const draftOnly = draftOnlyIds.has(n.stable_code)
        const dom = n.domain || n.category || 'other'
        const domainColor = DOMAIN_COLORS[dom] ?? DOMAIN_COLORS.other
        return {
          id: n.stable_code, name: n.name, stable_code: n.stable_code, status: n.status, draft_only: draftOnly,
          category: dom, severity_online: n.severity_online, node_kind: n.node_kind,
          // v2.1 节点大小按线上等级（P0 最大）；领域色板着色；draft 半透明；仅草稿边关联节点虚线空圈
          symbolSize: n.severity_online ? severitySize(n.severity_online) : 30,
          itemStyle: draftOnly
            ? { color: '#f5f7fa', borderColor: '#d79b35', borderWidth: 2, borderType: 'dashed' }
            : { color: domainColor, opacity: n.status === 'curated' ? 1 : 0.45 },
          label: draftOnly ? { color: '#9aa7b8' } : undefined,
        }
      }),
      edges: visibleEdges.map(e => ({
        source: e.source, target: e.target, edge_kind: e.edge_kind ?? 'causal',
        edge_type: e.edge_type ?? 'trigger',
        evidence_level: e.evidence_level,
        confidence: e.confidence, status: e.status, case_support_count: e.case_support_count,
        lineStyle: edgeLine(e),
        symbol: edgeSymbol(e.edge_kind),
      })),
      emphasis: { focus: 'adjacency' },
    }],
  })
  instance.off('click')
  instance.on('click', (params: echarts.ECElementEvent) => {
    const data = (params.data ?? {}) as { stable_code?: string }
    if (params.dataType === 'node' && data.stable_code) {
      nodeDialogNode.value = view.nodes.find(n => n.stable_code === data.stable_code) ?? null
      nodeDialogVisible.value = true
    }
  })
}

// ---------- 处置建议 ----------
const mitigations = ref<MitigationRow[]>([])

async function doMitigations(code: string, rootCauseCode?: string) {
  mitigations.value = []
  const res = await wrap('mitigations', () => okbApi.mitigations(code, rootCauseCode, true))
  if (res) mitigations.value = res.mitigations
}

// ---------- 症状反查 ----------
const indications = ref<IndicationRow[]>([])

async function doIndications(code: string, direction: 'incoming' | 'outgoing') {
  indications.value = []
  const res = await wrap('indications', () => okbApi.indications(code, direction, true))
  if (res) indications.value = res.indications
}

// trace 链处置：以链尾（候选根因）为被缓解异常、起点为根因挂靠过滤处置建议
async function chainMitigations(chain: TraceChain) {
  if (chain.hops.length === 0) return
  const start = traceCode.value.trim()
  const target = chain.hops[chain.hops.length - 1].target_stable_code
  await doMitigations(target, start)
  nodeDialogNode.value = { id: '', stable_code: target, name: target, category: '', status: 'curated', revision_id: '' }
  nodeDialogVisible.value = true
}

// ---------- 摄取 ----------
const ingest = reactive<{ kind: SourceKind; title: string; content: string }>({
  kind: 'internal_case', title: '', content: '',
})
const ingestResult = ref<IngestOutput | null>(null)

async function doIngest() {
  if (!ingest.title.trim() || !ingest.content.trim()) return void ElMessage.warning('标题与正文必填')
  const out = await wrap('ingest', () => okbApi.ingest({ ...ingest }))
  if (out) {
    ingestResult.value = out
    if (out.duplicate_content) {
      ElMessage.warning('该内容已入库过，本次未新增证据（印证不重复计数）')
    } else {
      ElMessage.success('摄取成功')
    }
  }
}

// ---------- 反馈 ----------
const report = reactive<{ diagnosisRef: string; edgeId: string; verdict: Verdict; notes: string }>({
  diagnosisRef: '', edgeId: '', verdict: 'confirmed', notes: '',
})
const reportResult = ref<ReportResult | null>(null)

async function doReport() {
  if (!report.diagnosisRef.trim() || !report.edgeId.trim()) return void ElMessage.warning('诊断引用与边 ID 必填')
  const out = await wrap('report', () => okbApi.report({
    diagnosis_ref: report.diagnosisRef.trim(), edge_id: report.edgeId.trim(),
    verdict: report.verdict, notes: report.notes,
  }))
  if (out) {
    reportResult.value = out
    ElMessage.success(out.recorded ? '反馈已记录' : '重复上报已忽略')
  }
}

// ---------- 复核与治理 ----------
async function doReviewQueue() {
  const res = await wrap('review', () => okbApi.reviewQueue())
  if (res) reviewEdges.value = res.edges
}

// 治理操作后同时刷新复核队列、已加载的清单与打开中的场景详情，避免页面间数据滞留
async function refreshAfterGovernance() {
  const refreshScenario = scenarioVisible.value && scenarioDetail.value
    ? doScenarioDetail(scenarioDetail.value.scenario.code).then(() => { scenarioVisible.value = true })
    : Promise.resolve()
  await Promise.all([doReviewQueue(), listRule.value ? loadAllLists() : Promise.resolve(), refreshScenario, loadScenarioCards()])
}

async function doConfirmEdge(id: string) {
  if (await wrap('review', () => okbApi.confirmEdge(id))) {
    ElMessage.success('已确认')
    void refreshAfterGovernance()
  }
}

async function doRejectEdge(id: string) {
  if (await wrap('review', () => okbApi.rejectEdge(id))) {
    ElMessage.success('已维持否决')
    void refreshAfterGovernance()
  }
}

// ---------- 展示辅助 ----------
function formatTime(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString()
}

function levelTag(level?: string): 'success' | 'warning' | 'info' | 'danger' {
  if (level === 'case_verified') return 'success'
  if (level === 'runtime_verified') return 'success'
  if (level === 'doc_explicit') return 'warning'
  if (level === 'expert_only') return 'danger'
  return 'info'
}

function levelLabel(level?: string): string {
  return ({ case_verified: '案例实证', runtime_verified: '运行实证', doc_explicit: '文档明示', inferred: '模型推导', expert_only: '专家经验' } as Record<string, string>)[level ?? ''] ?? level ?? '—'
}

function sourceLabel(kind: SourceKind): string {
  if (kind === 'internal_case') return '工单 / 复盘'
  if (kind === 'vendor_doc') return '厂商文档'
  return '专家经验'
}

function evalSummary(hop: { evaluations?: Array<{ result: string }> }): string {
  const evals = hop.evaluations || []
  if (evals.length === 0) return '无条件'
  const unknown = evals.filter(e => e.result === 'unknown').length
  if (unknown > 0) return `${unknown} 项待验证`
  return evals.every(e => e.result === 'passed') ? '条件满足' : '条件不满足'
}

function hopClass(hop: { evaluations?: Array<{ result: string }> }): string {
  const evals = hop.evaluations || []
  if (evals.some(e => e.result === 'unknown')) return 'unknown'
  if (evals.length > 0 && evals.every(e => e.result === 'passed')) return 'passed'
  return ''
}

// ---------- 页面切换按需加载 ----------
watch(() => props.page, page => {
  if (page !== 'okb:graph' && chart) { chart.dispose(); chart = null } // 容器随 v-show 常驻，但离开仍释放实例
  if (page === 'okb:list' && !listAnomaly.value) loadAllLists()
  if (page === 'okb:list' && !scenarioCards.value) loadScenarioCards()
  if (page === 'okb:anomalies' && !anomalyTypes.value) loadAnomalyTypes()
  if (page === 'okb:review' && !reviewEdges.value) doReviewQueue()
  if (page === 'okb:graph' && !graphLoaded.value) doGraph()
}, { immediate: true })

watch(graphIncludeDraft, () => { if (graphLoaded.value) doGraph() })
watch(graphDomainFilter, () => {
  if (graphLoaded.value && lastGraphView.value) renderGraph(lastGraphView.value)
})

onBeforeUnmount(() => { chart?.dispose(); chart = null })
</script>

<style scoped>
.okb-toolbar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.okb-anomaly-glossary { margin: 12px 0; border-top: 0; }
.glossary-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 8px 20px; padding: 4px 0; }
.glossary-item { display: flex; gap: 8px; align-items: baseline; font-size: 12px; }
.glossary-field { color: #14a0a6; white-space: nowrap; }
.glossary-name { color: #303133; white-space: nowrap; }
.glossary-desc { line-height: 1.5; }
.okb-toolbar-row { margin: 18px 0; }
.okb-search { width: 240px; } .okb-search-lg { width: 320px; } .okb-select { width: 140px; }
.okb-collapse { margin-top: 18px; border-top: 0; }
.okb-collapse :deep(.el-collapse-item__header) { font-size: 13px; }
.okb-collapse :deep(.el-collapse-item__wrap) { border-bottom: 1px solid #eef2f7; }
.okb-section-name { display: inline-flex; align-items: center; gap: 7px; font-weight: 600; margin-right: 10px; }
.okb-section-name .el-icon { color: #6c8bb1; }
.okb-arrow { color: #b8c4d4; margin: 0 6px; vertical-align: middle; }
.okb-graph-area { height: 520px; border: 1px solid #e5ebf2; border-radius: 10px;
  background: radial-gradient(circle, #d7e2f0 1px, transparent 1px) 0 0 / 22px 22px, #fafcff; }
.okb-chain { border: 1px solid #e5ebf2; border-radius: 10px; padding: 14px 16px; margin-bottom: 10px; background: #fbfcff; }
.okb-chain-head { display: flex; gap: 10px; align-items: center; margin-bottom: 10px; }
.okb-chain-hops { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.okb-hop { display: inline-flex; flex-direction: column; gap: 3px; border: 1px solid #d5e3f5; background: #f0f6ff; border-radius: 8px; padding: 7px 12px; }
.okb-hop.unknown { border-color: #f3d19e; background: #fffaf0; }
.okb-hop.passed { border-color: #bce3cd; background: #f0faf4; }
.okb-hop-name { font-size: 12px; font-weight: 600; color: #203249; }
.okb-hop-eval { font-size: 11px; color: #7b899d; }
.okb-chain-note { margin-top: 8px; color: #b26205; font-size: 11px; }
.okb-form { max-width: 760px; margin-top: 16px; }
.okb-success { margin-left: 12px; color: #38a078; font-size: 12px; }
.okb-evidence-head { display: flex; justify-content: space-between; align-items: center; margin-top: 0; }
.okb-evidence-item { border-top: 1px solid #eef2f7; padding: 12px 0; }
.okb-evidence-item:first-of-type { border-top: 0; }
.okb-evidence-meta { display: flex; gap: 8px; align-items: center; margin-bottom: 6px; }
.okb-evidence-content { background: #f6f8fc; padding: 10px; border-radius: 6px; font: 11px/1.7 "SFMono-Regular", Consolas, monospace; white-space: pre-wrap; overflow-wrap: anywhere; margin: 6px 0 0; }
.okb-mitigations { margin-top: 14px; border-top: 1px solid #eef2f7; padding-top: 10px; }
.okb-mitigations-title { margin-bottom: 8px; }
.okb-mitigation-row { display: flex; gap: 10px; align-items: center; padding: 6px 0; font-size: 12px; }
.okb-scenario-head { display: flex; gap: 10px; align-items: center; }
.okb-explain { margin: 10px 0; border: 1px solid #e4e9f0; border-radius: 8px; background: #fafbfd; }
.okb-explain-answer { font-size: 13px; line-height: 1.7; padding: 10px 14px; white-space: pre-wrap; }
.okb-explain-reasoning { font-size: 12px; color: #8a94a6; line-height: 1.6; padding: 4px 14px; white-space: pre-wrap; }
.okb-explain-cursor { display: inline-block; width: 6px; height: 14px; background: #409eff;
  vertical-align: text-bottom; animation: okb-explain-blink 1s steps(2) infinite; }
@keyframes okb-explain-blink { 50% { opacity: 0; } }
.okb-scenario-graph { height: 400px; width: 100%; border: 1px solid #e4e9f0; border-radius: 8px; background: #fafbfd; }
.okb-scenario-graph-legend { font-size: 12px; margin: 6px 0 2px; }
.okb-rule-checks { overflow-wrap: anywhere; }
.okb-rule-checks summary { cursor: pointer; }
.okb-rule-checks ul { margin: 4px 0; padding-left: 18px; }
.okb-rule-checks code { display: block; font-size: 11px; }
.okb-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; margin-top: 18px; }
.okb-card { --domain-color: #a0aec0; border: 1px solid #e5ebf2; border-top: 3px solid var(--domain-color); border-radius: 10px; padding: 14px 16px; cursor: pointer; background: #fbfcff; transition: box-shadow .15s, transform .15s; }
.okb-card:hover { box-shadow: 0 4px 14px #3479df1a; transform: translateY(-2px); }
.okb-card-head { display: flex; align-items: center; gap: 8px; }
.okb-card-dot { width: 9px; height: 9px; border-radius: 50%; background: var(--domain-color); }
.okb-card-name { font-weight: 600; font-size: 14px; color: #203249; }
.okb-card-desc { color: #7b899d; font-size: 12px; margin: 8px 0 10px; min-height: 32px; }
.okb-card-stats { display: flex; gap: 12px; flex-wrap: wrap; font-size: 12px; color: #52627a; }
.okb-card-stats b { color: #203249; }
.okb-card-health { display: flex; align-items: center; gap: 10px; margin-top: 10px; }
.okb-card-health .el-progress { flex: 1; }
</style>
