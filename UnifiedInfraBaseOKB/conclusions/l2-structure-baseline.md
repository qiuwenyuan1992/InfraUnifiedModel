# L2 结构基线结论

## 基线状态

- 当前版本：`l2_draft_v0.1`
- 当前状态：结构基线
- 证据状态：`expert_hypothesis`
- 真实事故支持计数：`incident_support_count=0`
- 真实事故验证：尚未开始

该基线是告警规则本体分类与专家假设传播骨架，不是 curated 知识，也不是已验证的诊断系统。

## 规模

| 项 | 数量 |
|---|---:|
| L2 draft 类型 | 84 |
| 来自告警规则的 L2 类型 | 83 |
| 推断型 L2 类型 | 1 |
| candidate 类型 | 166 |
| 映射到 L2 的 candidate | 111 |
| hold_active candidate | 16 |
| hold candidate | 26 |
| 状态事件 candidate | 13 |
| 生产规则 | 885 |
| 场景 | 21 |
| 共享直接关系 | 69 |
| trigger 关系 | 41 |
| risk 关系 | 21 |
| indicate 关系 | 7 |
| 条件 | 80 |
| 显式类型缺口 | 4 |
| fixture | 25 |
| 结构正例 | 23 |
| 条件负例 | 2 |

## 权威源

- L2 类型与 candidate 映射：`generated/review/l2_type_draft.csv`、`generated/review/l2_candidate_mapping_draft.csv`
- 共享直接关系：`model/l2_relations.json`
- 场景引用：`model/scenario_relations.json`
- 场景定义：`model/scenarios.json`
- 条件注册表：`model/conditions.json`
- 类型缺口：`model/l2_type_gaps.json`
- 结构回放：`generated/review/scenario_replay_report.csv`
- 规则级溯源：`generated/review/l2_alert_lineage.csv`

场景是类型图切片。共享关系的唯一权威定义在 `model/l2_relations.json`，场景只引用关系，不复制关系语义。

## 对象域

当前 84 个 L2 类型归属 8 个对象域：

| 对象域 | 覆盖范围 |
|---|---|
| 计算部件 | CPU、内存、主板、总线、网卡、加速器、显存 |
| 存储 | 物理盘、掉件、扩展柜、RAID 控制器、RAID 电池、I/O 路径 |
| 供电 | 市电、柴发、UPS、PDU、PSU、设备掉电、供电冗余 |
| 制冷与环境 | 冷机、机房环境、风扇、液冷泵、过滤器、漏液、过热风险 |
| 链路与光模块 | 端口拥塞、链路质量、链路中断、链路震荡、光模块 |
| 通道与可达性 | 通道质量、通道不可达、节点不可达 |
| 网络控制与服务 | BFD、路由协议、二层控制、转发表、防火墙、VPN、NAT、IP 冲突、WDM、组播、时钟 |
| 管理面与观测 | 管理通道故障、观测缺失、热效应待证 |

风险、容量与预测性健康是横切视图，不是第九个对象域，不重复计入对象域数量。

## 关系语义

### trigger

- 只允许 `trigger` 进入根因传播。
- `hierarchy`、`aggregation`、`same_event` 不进入根因链。
- trigger 表示相邻机理或相邻层级的直接因果传播。

### risk

- risk 表示风险或可能影响，不参与根因传播。
- 解释性 risk 的下游不作为根因候选。

### indicate

- indicate 表示提示信号，不自动解释目标。
- indicate 目标不机械排除出根因候选。
- 如果 indicate 目标有独立证据，该目标仍可作为根因或并发异常候选。

### 观测标注

- `infra.observation.visibility_loss` 表示观测缺失。
- `infra.observation.thermal_effect_pending` 表示热效应待证。
- 观测标注不作为根因。

## 根因候选规则

根因候选计算口径：

1. 排除已成立 trigger 的下游；
2. 排除解释性 risk 的下游；
3. 保留 indicate 目标；
4. 排除观测标注类型。

`root / intermediate / terminal / risk_only / isolated_by_design` 是关系覆盖与审核位置，不代表已确认根因、物理层级或故障严重度。

## 关键建模结论

- CE 与 UE 同属 ECC 错误本体，非 ECC 机制的内存硬件故障独立为 `memory_failure`。
- 盘、内存、网卡掉件统一为 `indicate`：掉件是可用性观测，不等于部件本体物理故障。
- PSU 掉件可以直接导致供电冗余丢失，属于组成关系，使用 trigger。
- 扩展柜故障指向 `storage.io_path_abnormal`，不写成成员物理盘故障。
- 风扇故障的热影响止于设备级热风险标注，不直接写成机房环境异常。
- UPS 输入中断到输出中断必须同时满足无旁路与电池耗尽。
- 路由、二层控制、转发表异常默认影响通道可达性，不默认实体化为节点不可达。
- `node_reachability_failure` 只保留两类直接入口：
  - 设备掉电并有同节点、独立探活证据；
  - 所有通道不可达或唯一路径失效。
- `channel_reachability_failure` 是通道层可达性故障，可承载专线、WDM、链路、VPN、NAT、IP 冲突、路由、二层控制与转发表等成因。
- 管理通道故障指向观测缺失，不实体化为节点可达性故障。
- 组播服务故障不连单播通道可达性。
- RAID 阵列状态是显式类型缺口，不用单盘故障、控制器故障或 I/O 路径异常代替。

## 类型缺口

当前显式 gap：

- `infra.compute.node_unavailable`
- `infra.compute.node_boot_abnormal`
- `infra.network.multicast_service_unavailable`
- `infra.storage.raid_array_state_abnormal`

gap 不混入 84 个 L2 类型。任何关系引用 gap type 都会被结构校验拒绝。

## 结构校验结论

当前结构回放结论：

- 21 个场景；
- 69 条共享关系；
- 75 条场景引用；
- 0 条重复场景引用；
- 0 条悬空场景引用；
- 0 条未使用共享关系；
- 80 个条件全部注册且全部使用；
- 0 个未注册条件；
- 0 条关系引用 gap type；
- 23 个结构正例通过；
- 2 个条件负例按预期失败。

结构回放通过表示 schema、引用、条件三态和场景预期自洽，不表示真实事故诊断有效。
