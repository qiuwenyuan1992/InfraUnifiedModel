# BaseOKB MySQL 管理第一期结论

## 里程碑状态

BaseOKB 已完成独立 MySQL 管理第一期闭环：

1. MySQL 独立 schema `baseokb`；
2. snapshot 单事务导入；
3. 管理服务统一从 MySQL 读取结构数据；
4. Family 人工审核工作流；
5. 审核统计与导入历史；
6. 确定性导出与下载。

该里程碑是管理与审核闭环，不代表真实事故验证，也不把 `draft` 提升为 `curated`。

## 权威边界

| 层 | 权威 |
|---|---|
| 知识结构 | `model/*.json`、`generated/review/*.csv` 与不可变 snapshot |
| 运行时读取与审核 | MySQL schema `baseokb` |
| 版本与代码 | Git |
| 导入/导出契约 | CSV 与 manifest |

MySQL 不允许直接修改 L2 结构、candidate 映射、关系、条件、场景或跨域裁决。结构变更必须走文件修订、Git 审核、新 snapshot、重新导入。审核事件只改变人工审核状态，不改变知识结构。

## 导入结论

当前导入 snapshot：

```text
baseokb-l2-draft-v0.1-20261208
```

当前 MySQL 数据规模：

| 表 | 数量 |
|---|---:|
| L2 类型 | 86 |
| candidate | 166 |
| family | 77 |
| family-candidate 映射 | 166 |
| 告警规则 lineage | 885 |
| 条件 | 80 |
| 共享关系 | 69 |
| 关系条件 | 96 |
| 场景 | 21 |
| 场景类型 | 103 |
| 场景关系引用 | 75 |
| 跨域裁决 | 10 |

导入器为单 SQL 脚本、单 MySQL 会话事务执行。失败整体回滚；重复导入幂等；同一 snapshot id 且 manifest hash 不同会拒绝导入；同一 model version 可以承载多个 snapshot。

## 审核结论

审核对象当前覆盖 Family。状态机为：

```text
pending → in_review → approved / rejected / blocked / skipped
rejected / blocked / skipped / approved → pending
```

审核事件 append-only，数据库触发器禁止 UPDATE/DELETE。事件包含 `idempotency_key`、`previous_event_hash` 与 `event_hash`，重放校验事件哈希、事件链、状态链、任务状态和状态投影。

人工审核必须使用服务端白名单身份。`rejected`、`blocked`、`reopened` 必须填写审核意见；审核意见与证据进入事件留痕。审核通过不改变 `review_status` 结构基线，也不改变证据状态。

## 导出结论

导出使用 MySQL 当前结构数据与最新审核状态，不读取文件中的旧审核状态。导出文件：

```text
l2-types.csv
families.csv
relations.csv
manifest.json
```

导出固定列顺序与行顺序，manifest 记录 SHA-256、行数、`review_event_head` 与导出器版本。`export_id` 使用：

```text
{snapshot_id}-review-{review_event_head}
```

同一 snapshot 与同一事件头重复导出幂等复用；审核事件变化后生成新导出；同一 export id 下内容不同会报 `export_id_conflict`。

## 已验证项

- MySQL schema migration 幂等；
- snapshot dry-run、重复导入、失败回滚、多 snapshot 导入；
- 审核创建、开始、通过、驳回、阻断、跳过、重开；
- 并发同一 lock version 仅一个提交成功；
- 事件重放 valid；
- 同一事件头重复导出 already_exists；
- 事件头变化生成新 export_id；
- MySQL 模式服务测试 8 个通过；
- 前端测试 220 个通过；
- 前端生产构建通过。

## 未决项

- 真实 incident 数据接入尚未开始，`incident_support_count` 仍为 0。
- `expert_hypothesis` 到 `incident_verified` 的证据升级必须单独立项，不通过人工审核或 MySQL 管理动作完成。
- 审核人白名单目前来自环境配置，尚未接入统一身份系统。
- 导出历史 UI 可继续扩展，但不影响第一期闭环。
