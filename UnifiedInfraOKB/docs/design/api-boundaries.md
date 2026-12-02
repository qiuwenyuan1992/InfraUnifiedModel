# OKB v2 API 边界：REST 查询原语

日期：2026-11-16。**v2.1 修订：2026-11-20**——契约经 v2.1 修订机制变更（授权：用户 2026-11-20 批准"边语义三分"方向）：lookup/trace 增加非因果边（same_event/same_family）的**标注式返回**语义（不参与遍历），lookup 支持结构化 signature。原"接口契约在本文件冻结"改为"接口契约冻结于本文件；变更走修订记录"。接口形态：**REST 即可，本期不做 MCP**。消费者：诊断 Agent（主要）、专家最小界面（复用同一 API）。

**v2.2 修订：2026-12-02**——登记 `indications` 症状指示查询为第五个读原语（授权：用户 2026-12-02 批准"OKB 加出口"——场景候选解释条件化机制透出 REST 供诊断消费；实现先于本登记落码，本修订补齐契约与 F5 的 revision_id 字段）。"四原语"表述自此指 lookup/trace/evidence/report 四个基线原语，indications 为增补读原语。

**v2.3 修订：2026-12-02**——登记**知识添加环**接口（授权：用户 2026-12-02 批准"知识空白上报 + 新边候选提案"切片）：`POST /api/v1/gaps` 空白上报、`GET /api/v1/gaps` 空白队列、`POST /api/v1/edge-candidates` 新边候选提案、`GET /api/v1/edge-candidates` 候选队列、`POST /api/v1/edge-candidates/{id}/approve|reject` 专家裁决。填补"反馈只调节既有知识、不能添加新知识"的闭环缺口；签发纪律不变——AI 提案永为候选，专家 approve 只落 draft 边，升 curated 仍走既有签发流。

## 1 查询原语

### 1.1 lookup —— 告警入口

```
GET /api/v1/lookup?alert_signature=<sig>
GET /api/v1/lookup?domain=<d>&channel=<ch>&sig_key=<k>   （v2.1：结构化 signature）
```

返回：候选异常列表，每项含 anomaly stable_code、display name、confidence、evidence_level、来源计数、revision_id；**v2.1 增**：`severity`（severity_online + severity_dict）、`node_kind`、`clock_hint`，以及两类关联标注（均不进入候选因果链，仅供消费方聚合证据/对比）：
- `same_event_peers`：同一物理事件的另一面（例：服务器 Link Down 查出交换机 Port Down 同事件对端，供"双侧同时告⇒链路本体坏"分流）
- `family_peers`：同族对比候选（例：CRC 双侧对比）

### 1.2 trace —— 候选因果链遍历

```
GET /api/v1/trace?anomaly_id=<id>&max_hops=3&top_k=5&facts=<URL编码的观测事实JSON,可选>
```

- `facts`（可选，F3）：调用方已掌握的观测事实（指标、状态、环境）。
- 返回：top-k 候选根因链；每跳带：边 ID、**edge_kind**、触发条件及求值结果 `passed / failed / unknown`、时间约束（v2.1 含传播延迟档 seconds/minutes/hours）、证据等级、出处 ID、revision_id。
- **v2.1 遍历语义（三分）**：`edge_kind=causal` 的边可遍历前进；`same_event`/`same_family` 的边**不可遍历**——trace 只沿 causal 边构建根因链，非因果关联在响应的 `relations` 区返回（同事件对端/同族对端列表，带对方 severity），消费方用于证据聚合与对比诊断，不推进链。
- `unknown` 的条件作为"待验证检查项"返回，由调用方取证——这是 evidence-driven 诊断的输入。
- 条件不满足（failed）的边不可走；跨跳组合显式标注"逐跳已核 / 组合推导"。
- 输出有界：max_hops 默认 3，top_k 默认 5，防止调用方上下文饱和。**v2.1 场景建议**：跨域级联场景（制冷失效→次生火灾类）实测需 5-6 跳，调用方按场景传 `max_hops=6`；跳数建议值可随 causal_rule 的场景标记（scenario ref）下发。

### 1.3 evidence —— 出处回链

```
GET /api/v1/evidence?id=<node_or_edge_id>&evidence_id=<可选>
```

- 返回：证据列表，每项含 evidence_level、source kind、fragment 回链（摘要与原文）。
- 权限（F4）：本期不启用（2026-11-16 用户决定，后置 S3）——原文直返；S3 启用后按 fragment 级 permission_level 校验，未授权只返回 summary。

### 1.4 report —— 反馈飞轮入口（F3）

```
POST /api/v1/report
{ "diagnosis_ref": "...", "used_edges": ["edge_id..."], "verdict": "confirmed|rejected", "operator": "服务端识别", "notes": "..." }
```

- 语义：上报本次诊断使用的边与最终人工/系统判定。
- 效果：确认和反例均保留反馈记录；反例将边标记为有争议、进入复核队列，不撤回专家签发的版本。反馈不是签发。
- 幂等：同一 diagnosis_ref + edge 重复上报不重复计数。

### 1.5 indications —— 症状指示查询（v2.2 增）

```
GET /api/v1/indications?anomaly_code=<code>&direction=outgoing|incoming
        &include_draft=<bool,可选>&facts=<URL编码的观测事实JSON,可选>
```

- 语义：`indicate` 边（条件性症状解释）双向查询。`direction=incoming`：症状反查候选根因（诊断反查核心入口——每行 `other_code` 为候选根因，附待核验前提）；`direction=outgoing`：根因正查会表现的症状。
- 返回行：`conditions`（前提子句 fact_key/op/value/label）、`evaluations`（逐条 `passed/failed/unknown` 求值）、`edge_id`、`revision_id`（F5）、`other_code`/`other_name`、`direction`、`evidence_level`、`confidence`、`status`。
- `unknown` 前提与 trace 同语义：作为待验证检查项交调用方取证——候选解释成立与否由前提核验决定，不凭观测直接断言；条件 `failed` 的边不返回（不可走）。
- draft 默认排除，除非 `include_draft=true`（与其他读原语一致）。

## 2 管理与摄取接口（S0/S2 切片）

- 案例摄取：`POST /api/v1/sources`（internal_case 上传 → 脱敏校验 → 打 sensitivity_cleared）。
- LLM 结构化提取任务：提交后异步执行，结果以 draft 候选呈现，不直接入图。
- **知识空白上报（v2.3 增）**：`POST /api/v1/gaps` `{ "anomaly_code": "...", "diagnosis_ref": "...", "notes": "..." }`——诊断发现"归一命中但图上无可用知识"时登记空白；幂等键 anomaly_code+diagnosis_ref；悬空 code 拒绝（未登记告警走 unmapped 人工路径，不混入本通道）。`GET /api/v1/gaps?status=pending|resolved` 为空白队列（治理读）。
- **新边候选提案（v2.3 增）**：`POST /api/v1/edge-candidates` `{ "source_stable_code": "...", "target_stable_code": "...", "edge_kind": "causal|same_event|same_family", "edge_type": "trigger|indicate|mitigate|prevent（仅 causal）", "conditions": [...], "time_constraints": "...", "reason": "必填", "gap_id": "可空，关联空白" }`——提出图中尚不存在的关系完整草案；端点节点必须已存在（悬空提案拒绝）；非因果边不得携带 edge_type；同形态 pending 候选去重。`GET /api/v1/edge-candidates?status=` 为候选队列（治理读）。
- **候选专家裁决（v2.3 增，仅专家）**：`POST /api/v1/edge-candidates/{id}/approve`（空体）——落 **draft** 边入图（expert_only 证据级、出生修订留痕、关联空白自动闭环 resolved），升 curated 仍走既有签发流，两阶段不变；`POST /api/v1/edge-candidates/{id}/reject` `{"reason": "..."}`——留痕不落边，空白保持 pending。非 pending 候选重复裁决 → 409 冲突。
- 关系批量签发：`GET /api/v1/review/edges/pending` 预览未签发、无争议的关系及当前 `revision_id`；`POST /api/v1/review/edges/approve-batch` 提交同一清单和 `batch_id`。批次成功后重放不会重复签发；版本不符则整批不生效，重新预览。
- 修订：`GET /api/v1/edges/{id}/governance` 查看生效版本、提案和历史；`POST /api/v1/edges/{id}/proposals` 基于指定版本提出修改；`POST /api/v1/edges/{id}/proposals/{proposalId}/approve` 或 `/reject` 由专家裁决。退回修订不撤回生效版本。
- 治理请求的 Bearer 凭据由服务端核验，审计保存服务端配置的主体姓名或标识，不存凭据本身。贡献者可提出修订。共享服务的签发与旧版 `/edges/{id}/confirm`、`/reject` 仅允许专家。单机工作台使用单独的本机模式，无需登录；只接受本机页面的审核操作，仍须核对版本、显式确认并保存修订记录。

## 3 通用约束

- **所有读响应携带 revision_id**（F5）：调用方答案可复现，钉住修订版本。
- 知识按需查询，不提供"全量导出给 prompt"的接口。
- 错误语义：`404`（实体不存在）、`422`（内容/Schema 不合法，含脱敏校验失败）。
- 草稿（draft）知识在 trace/lookup 结果中默认排除，除非显式 `include_draft=true`（本期无审核权限门槛，S3 启用后须审核权限）。
- 接口契约在本文件冻结；实现切片顺序仍为 S0 建馆 → S1 查询（先建馆后查询）。
