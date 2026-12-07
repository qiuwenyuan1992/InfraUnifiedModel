# BaseOKB 结论目录

本目录只保存**当前有效结论**。不放过程记录、评审往返、临时分析、待办事项或阶段性计划。

## 当前结论文件

- [L2 结构基线结论](l2-structure-baseline.md)
- [告警到场景与传播结论](alert-to-scenario-and-propagation.md)
- [L2 类型总表](l2-types.csv)
- [网络 L2 类型投影](network-l2-types.csv)
- [网络告警规则投影](network-alert-rules.csv)

## 维护规则

任何影响 BaseOKB 语义结论的变更，都必须在同一变更中同步更新本目录：

- L2 类型、candidate 映射、场景、关系、条件、gap、fixture 结论发生变化；
- 根因传播、risk/indicate 语义、证据边界或冻结口径发生变化；
- 结构基线版本或回放结论发生变化。

结论失效时必须直接修改对应结论文件，不得保留过期结论。过程材料继续放在 `docs/development/`、`generated/review/` 或其他工作目录，不进入本目录。

## 结论 CSV 定位

结论 CSV 是当前有效基线的人读与审阅投影，由 `tools/export_l2_conclusions.py` 自动生成，不能手工编辑。

当前结论仍是 `l2_draft_v0.1`、`expert_hypothesis`、`incident_support_count=0`，尚无真实事故验证。权威源是 `model/*.json` 与标准化规则数据；`generated/review/l2_alert_lineage.csv` 与本目录 CSV 都是派生投影。

`network-l2-types.csv` 按包含 network candidate 的 L2 类型筛选，包含跨域共享类型；`network-alert-rules.csv` 只包含映射到 L2 的 103 条 network 生产规则，不含 hold、状态事件或测试规则。`outgoing_relations` 只表示出边，不表示完整依赖图。
