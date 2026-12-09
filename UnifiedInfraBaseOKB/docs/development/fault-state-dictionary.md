# 跨域 fault_state 字典

## 目的

`fault_state` 统一描述告警规则在触发时刻的状态语义，供 server、network、DCI 三域共用，并作为 L0 observation 聚合的状态输入。`candidate_fault_type` 表示故障本体或对象，`fault_state` 表示状态，两者不互相替代。

## 枚举

| 值 | 定义 | 典型例子 |
|---|---|---|
| `fault` | 持续故障或明确功能失效 | 端口 Down、PDU 双路掉电、物理盘故障、链路中断 |
| `degrade` | 质量、健康或性能劣化，功能仍可用但偏离正常 | CRC、误码率、SNR、光功率劣化、SMART 异常、温度/湿度异常 |
| `risk` | 资源容量或运行风险，当前尚未故障 | CPU/内存过高、会话表过高、机柜电流超峰值、磁盘剩余容量不足 |
| `protective` | 系统主动触发保护动作，以避免损伤或维持兜底能力 | GPU 热降频、波分保护倒换、柴发启机、UPS 电池放电 |
| `predictive` | 预测模型或指标提示即将故障，但故障尚未发生 | 磁盘预测性故障、PSU 预测性故障 |
| `recovery` | 恢复、解除、正常或 Up/Back 通知 | 端口 Up、PowerSupplyNormal、FailureCleared、InputBack |
| `null` | 状态无法判定，不参与故障态聚合 | 仅厂商 OID、OEM 保留 trap 或泛化入口，且规则名无法判断状态 |

`null` 是空值，不是枚举值。禁止增加 `unknown` 作为第七个枚举，避免下游把“未知”误当成“非故障”。

## 派生规则

1. `is_fault_state=1` 当且仅当 `fault_state=fault`。
2. `fault_state` 为 `null` 时，`is_fault_state=0`，并保留 `ambiguity`。常见值包括 `blocked`、`external_rule_only`、`state_unknown`、`state_code_semantics_unknown`、`mode_code_semantics_pending`、`shutdown_reason_pending`。其中 `state_unknown` 表示源数据明确报告状态未知，`state_code_semantics_unknown` 表示厂商状态码方向无法解释。
3. `severity_normalized` 只表示影响或紧迫度，不能用于推导 `fault_state`。
4. `subtype` 必须保留原始动作或入口语义，例如 `diesel_start`、`system_power_failure`、`slot_or_part_loss`。`fault_state` 是基于后果的判断，不能覆盖 `subtype`。
5. 外部规则能从规则名明确判断 fault 类入口时，仍可标 `fault`，并保留 `ambiguity=external_rule_only`；仅厂商 OID 或泛化入口无法判断时使用 `null`。
6. 类型汇总中的 `fault_state` 表示该类型下规则状态的主导值，取规则数最多的状态；并列时按状态名排序。`state_is_mixed=1` 表示该类型包含多种状态，`state_distribution` 记录各状态的规则数，例如 `fault:22|null:1`。mixed 类型汇总行的 `is_fault_state` 输出空值，不参与故障规则数统计；`fault_rule_count` 和 `enabled_fault_rule_count` 始终从明细统计。明细仍以每条规则的 `fault_state` 为准。
7. 本体跨域的规则暂留来源域的 `external_event.unclassified`，用 `subtype` 标注真实本体，例如 server 源中的交换机端口 Down 使用 `network_port_down`。状态仍按规则名和触发条件逐条判定；后续跨域归并时按本体迁入目标域类型。

## 判定顺序

按以下顺序判定，先判断保护动作，再判断恢复通知：

1. `protective`：确认是系统主动兜底或避免损伤的保护动作。
2. `recovery`：确认是 normal、deassert、cleared、up、back 或恢复通知。
3. `predictive`：确认是预测模型或即将失效预警。
4. `risk`：确认是容量、水位或阈值风险，当前尚未故障。
5. `degrade`：确认是质量、健康或性能劣化。
6. `fault`：确认是功能失效、中断、持续故障或故障结果。
7. `null`：仅厂商 OID、泛化入口，且无法从规则名判断状态。

顺序中的保护动作必须按后果判断，不能按动作词批量命中。例如柴发启机是主动兜底，归 `protective`；市电进线开关分闸是失电结果，归 `fault`；UPS 电池开关分闸可能是电池回路故障、保护分闸或维护操作，状态码语义未确认时归 `null`。

保护类动作如果带有“切换故障”“切换失败”“倒换故障”“倒换异常”“启机失败”“放电故障”“降频失败”等动作与失败语义的组合，表示保护机制未按预期工作，归 `fault`，不归 `protective`。规则名开头的 `【故障】` 只是告警类别标签，不能单独证明保护动作失败；例如“【故障】设备主控板切换”先按保护动作处理，若外部规则无法确认主动保护切换，则降为 `null + external_rule_only`。“波分倒换故障”“柴发启机失败”归 `fault`。

机器匹配规则中的 `protection_failure_groups` 表示保护动作与失败/故障/异常语义的组合，例如“柴发启机失败”必须同时命中“启机”和“失败”才进入 `fault`。英文事件码使用 token 匹配，避免 `Supply` 误命中 `up`、`Abnormal` 误命中 `normal`。

## 电力与动环边界

- 状态迁移通知、保护动作、故障结果是三类不同语义，必须用 `subtype` 区分。
- `fault_state` 按触发后的系统状态判断，不按设备动作名判断。
- 市电进线开关分闸、UPS 输入/输出中断、变压器输出中断、PDU 双路掉电归 `fault`。
- 分闸按后果判断：市电进线开关分闸导致后级失去市电输入，归 `fault`；UPS 电池开关分闸可能表示电池回路故障、保护分闸或维护操作，状态码语义未确认时归 `null` 并保留 `state_code_semantics_unknown`。
- 柴发启机、UPS 电池放电、波分保护倒换、GPU 热降频归 `protective`。
- 市电电压异常、UPS 电池电压异常、电池温度异常、供液/回液温度超过设计运行范围、滤网堵塞归 `degrade`。
- 机柜或列头柜电流超业务峰值、技术峰值、超电提醒、电池剩余容量异常归 `risk`。
- 部件内部介质温度与环境温度分开判断：CPU、GPU、电源、电池单体等部件内部介质或测点温度表示设备健康或部件劣化，按 `fault`/`degrade` 判断；制冷回路供液/回液温度超过设计运行范围，说明冷却服务质量或能力劣化，归 `degrade`，若仍处于合格范围但接近余量边界则归 `risk`，若已造成冷量中断或 CDU/泵功能失效则归 `fault`；冷通道、机房环境温度和湿度表示运行环境风险，归 `risk`，严重程度由 `severity_normalized` 表达。
- UPS 供电模式异常是模式偏离预期，不是主动切换动作；结合运行模式与输出状态判断为 `fault` 或 `degrade`，不默认 `protective`。

## 例外

- `VD_state=Interim Recovery` 是 RAID 降级或重建状态，不判 `recovery`，保留 `fault`。
- `MTLink 永久性不可恢复错误` 是永久故障，不判 `recovery`，保留 `fault`。
- `server.system.hw_or_power.fault` 这类泛化系统入口放在低置信度系统级入口族审核，不作为根因终态。

## 机器可读输出

规范维护在本文档。后续生成 `generated/fault_state_dictionary.json` 与 `generated/review/fault_state_dictionary.csv` 供脚本复用；`generated/` 是本地产物，规范以本文档为准。
