# L0 observation 签名键草案（adapter 阶段待办，暂缓执行）

## 目标

本文保留 BaseOKB 三域告警规则进入 L0 observation 的身份键设计，作为 adapter 阶段待办。按当前推进顺序，本库先完成 L3 度量、全量邻居等价与词表定稿；词表和 `observation_candidates` 映射未定稿前，不在本库生成 L0 归一产物。

## 身份键与分析投影

L0 observation 的持久身份沿用既有数据模型：

1. `domain`
2. `channel`
3. `sig_key`

`sig_key` 中可以包含归一化后的来源事件码、对象类型/角色、指标键和原始事件方向；具体资产、端口、机柜实例留在 L3 scope 或运行时上下文，不进入 L0 模板身份。

`event_direction` 是 `sig_key` 的一部分，用原始事件方向或状态码区分 Down/Up、assert/deassert。`fault_state` 是从事件方向和后果派生的审核判断，不进入 L0 身份；字典修正或映射调整只能改变 provisional projection，不能重写 L0 observation 身份。

当前另有一个七字段 provisional 分析投影：

1. `domain`
2. `unified_type`
3. `object_role`
4. `metric_key`
5. `event_direction`
6. `comparison_direction`
7. `fault_state`

该投影用于发现对象/指标归一问题、碰撞和层级误合并，不作为 L0 持久主键。`unified_type` 与 `fault_state` 属于映射审核线索；外部规则解析或状态修正不应重写 L0 身份。若 Up/Down、assert/deassert 需要影响身份，应进入 `sig_key` 的原始事件方向或状态码。

## 层级规则

`cross_domain_type_mapping.csv` 的 `relation` 是 L0 聚合的约束：

- `same_fault_body`：可以在 L1 共享候选本体，但 observation 仍需对象和端点区分实例。
- `same_fault_body_different_state`：不合并 fault_state，状态是身份的一部分。
- `same_fault_hierarchy`：保留层级 observation，只允许在因果图中表达上下层关系。
- `same_risk_body`：风险类共享风险层，但 subtype 和对象仍区分实例。
- `pending_external_rules`：仍保留为 L0 unmapped observation，用 `gap_hint=adapter_gap/dict_gap` 跟踪；不应进入正式 L1/L2 候选映射。

## null 与测试规则

- `fault_state=null` 不参与故障态聚合，但必须单独统计，输出到 `unresolved_count` 或同等视图。
- 测试规则进入 L0 前必须剔除，原始规则仍保留在 raw 与 `alert_rules.jsonl` 审计链中。

## 当前缺口

1. `object_role` 只表达对象类型/角色，例如 server NIC、switch port、UPS input；不填充事件或故障语义，真实实例 ID 留在 L3。
2. `metric_key` 按通道语义区分：metric/exporter/telemetry 等采集类来自结构化 field/path；syslog/snmptrap 等事件类使用归一事件码。没有证据时保留 `unspecified`，不用 subtype 填充。工具路径、常量过滤项、操作符派生值和截断 path 不作为指标，例如 `$.raid_tools`、`$.increase_errors`。
3. PromQL 或多指标表达式不把首个 token 写成 metric。当前仅接受全部有效 signal 指向同一个 path 的情况作为 canonical `metric_key`；聚合、比较、多指标表达式完整保留在 `raw_metric_paths`，无法确认时 `metric_key=unspecified`。多 signal、多相、多测点规则不默认第一条为主指标，辅助工具条件与保护性边界条件不参与 canonical 提取。
4. `event_direction` 只表达原始事件方向。`正常值为` 是基准说明，`不可恢复` 与 `Interim Recovery` 是故障例外，均不得判为 clear。
5. `comparison_direction` 区分 `above / below / out_of_range / state_change / unspecified`。规则名明确“超/低于”时名称优先，避免保护性合法范围条件覆盖主告警方向；主指标 signal 同时包含高低阈值时输出 `out_of_range`；状态值比较输出 `state_change`。冷通道温度高温与低温、湿度高湿与低湿必须拆分。
6. `metric_key_source` 区分 `structured_signal_path` 与 `candidate_type_mapping`。前者是单 path 结构化证据；后者是候选类型映射产生的较低置信度推断，后续应被人工审核或原始 path 验证替换。`raw_metric_paths` 是原始证据，不能与 canonical 归一结果混用。
7. 启停状态不进入 observation 身份。禁用规则不生成活跃 observation，但保留规则表审计记录。
8. `pending_external_rules` 保留为 L0 unmapped observation，用 gap_hint 跟踪，不进入正式 L1/L2 候选映射。

## 暂缓说明

`object_role`、`metric_key`、`event_direction`、`comparison_direction` 属于 adapter / 生产端归一，不属于知识库建设任务。`build_observation_signatures.py` 仅保留为 adapter 阶段参考实现，不进入当前命令流水线；对应 generated 产物已撤下，避免把未定稿的 `cross_domain_type_mapping.csv` 当作 L0 归一依据。

## 历史试算结果（已撤下）

2026-12-03 曾按现有草稿规则试算，产物更名为 `provisional_observation_projection.csv`。完成结构化 signal 提取和方向拆分后：

- 生产规则 1,279 条，启用 1,166 条。
- provisional projection 282 组。该数字包含 `comparison_direction`，且不再接受扁平化 trigger_signal 的首个 token 或多 path 规则的第一个 path，不能与前一版 229/205/288/294 直接比较。
- canonical metric_key 明确 376 条，其中 243 条来自单 path 结构化 signal 证据，133 条来自候选类型映射。PromQL 聚合表达式、工具路径、常量过滤项、多相/多测点未确认主信号和截断 path 不再写成 metric。
- canonical object_role 明确 133 条，event_direction 明确 359 条，comparison_direction 明确 533 条，仍需人工归一。
- normalization_pending 1,261 条，review_flag 1,261 条。`review_flag` 覆盖任一字段缺口或原始 ambiguity；后续人工归一应优先处理有 `raw_metric_paths` 但 canonical 仍为 unspecified 的记录。
- pending_external_rules 68 条均填 `gap_hint=dict_gap`；已有候选但依赖外部复核的规则保留 `ambiguity`，不再误填 gap_hint。

该结果只说明当前规则粒度下的类型骨架，不是正式 observation 数量，更不能作为压缩基线。大量 `object_role`、`metric_key`、`event_direction` 和 `comparison_direction` 仍为 `unspecified`；必须完成对象角色和指标归一后再评估真实规模。

该试算的结论只用于 adapter 需求说明，不进入当前 BaseOKB 工作底稿。
