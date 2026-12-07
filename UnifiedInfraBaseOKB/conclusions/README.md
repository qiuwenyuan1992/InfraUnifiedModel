# BaseOKB 结论目录

本目录只保存**当前有效结论**。不放过程记录、评审往返、临时分析、待办事项或阶段性计划。

## 当前结论文件

- [L2 结构基线结论](l2-structure-baseline.md)
- [告警到场景与传播结论](alert-to-scenario-and-propagation.md)

## 维护规则

任何影响 BaseOKB 语义结论的变更，都必须在同一变更中同步更新本目录：

- L2 类型、candidate 映射、场景、关系、条件、gap、fixture 结论发生变化；
- 根因传播、risk/indicate 语义、证据边界或冻结口径发生变化；
- 结构基线版本或回放结论发生变化。

结论失效时必须直接修改对应结论文件，不得保留过期结论。过程材料继续放在 `docs/development/`、`generated/review/` 或其他工作目录，不进入本目录。
