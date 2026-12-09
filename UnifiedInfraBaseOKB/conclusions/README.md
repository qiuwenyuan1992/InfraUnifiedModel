# BaseOKB 结论目录

本目录只保存**当前有效结论**。不放过程记录、评审往返、临时分析、待办事项或阶段性计划。

## 当前结论文件

- [L2 结构基线结论](l2-structure-baseline.md)
- [MySQL 管理第一期结论](mysql-management-baseline.md)
- [告警到场景与传播结论](alert-to-scenario-and-propagation.md)
- [Candidate、Family 与 L2 的区别](type-layer-semantics.md)
- [L2 类型总表](l2-types.csv)
- [服务器 L2 类型投影](server-l2-types.csv)
- [服务器告警规则投影](server-alert-rules.csv)
- [网络 L2 类型投影](network-l2-types.csv)
- [网络告警规则投影](network-alert-rules.csv)
- [DCI L2 类型投影](dci-l2-types.csv)
- [DCI 告警规则投影](dci-alert-rules.csv)
- [三域传播关系投影](cross-domain-propagation.csv)

## 维护规则

任何影响 BaseOKB 语义结论的变更，都必须在同一变更中同步更新本目录：

- L2 类型、candidate 映射、场景、关系、条件、gap、fixture 结论发生变化；
- 根因传播、risk/indicate 语义、证据边界或冻结口径发生变化；
- 结构基线版本或回放结论发生变化。

结论失效时必须直接修改对应结论文件，不得保留过期结论。过程材料继续放在 `docs/development/`、`generated/review/` 或其他工作目录，不进入本目录。

## 结论 CSV 定位

结论 CSV 是当前有效基线的人读与审阅投影，由 `tools/export_l2_conclusions.py` 自动生成，不能手工编辑。

当前结论仍是 `l2_draft_v0.1`、`expert_hypothesis`、`incident_support_count=0`，尚无真实事故验证。权威源是 `model/*.json` 与标准化规则数据；`generated/review/l2_alert_lineage.csv` 与本目录 CSV 都是派生投影。

分域投影按“该 L2 类型包含对应域 candidate”筛选，包含跨域共享类型。分域规则文件只包含已映射到 L2 的该域生产规则，不含 hold、状态事件或测试规则；共享类型的全局规则数在 `l2-types.csv` 中查看。`outgoing_relations` 只表示出边，不表示完整依赖图。

`cross-domain-propagation.csv` 展示被跨域复核列入候选的 L2 传播关系，来源集合不同的边自动进入，来源集合相同但存在实例差异的边由人工裁决补入。`source_set_kind` 只描述告警来源集合：`same_domain`、`source_overlap`、`cross_domain`。`propagation_kind` 描述语义：`object_cross_domain` 表示对象域明确变化；`instance_dependent` 表示同一条类型边在不同实例中可能是跨域或同域；`source_overlap_only` 表示表观跨域来自跨域共享类型；`cross_domain_source_only` 表示仅来源集合不相交、当前未裁决为对象域跨域；`observation_annotation` 表示观测或影响标注，不进入根因传播。`dci|network|server` 的观测标注表示该标注可服务三域诊断，不是三域各自的独立故障本体。

当前 24 行中，明确对象域跨域 5 行，实例待判 5 行，来源共享 11 行，来源集合不相交但未裁决对象域跨域 0 行，观测标注 3 行。这张表是候选清单和语义裁决投影，尚无真实事故实例验证。
