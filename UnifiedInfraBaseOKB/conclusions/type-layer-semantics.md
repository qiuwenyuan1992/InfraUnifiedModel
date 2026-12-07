# Candidate、Family 与 L2 的区别

## 三层语义

### 原始告警规则

原始告警规则是监控系统里的具体策略，例如一条 CloudBee、NetOps 或 DCI 规则。它回答：

> 系统用什么条件触发这条告警？

原始规则包含规则名、来源系统、通道、启停状态、触发条件、原始引用等信息。

### candidate

`candidate_fault_type` 是候选故障类型，例如：

```text
server.cpu.fault
net.qos.drop.high
dci.power.ups.output_interrupt
```

它回答：

> 这条原始规则看起来指向哪类故障入口？

candidate 仍带有来源域前缀，例如 `server`、`net`、`dci`，用于保留来源语义和审核状态。

candidate 不是最终故障本体。一个 candidate 可能被映射到 L2，也可能因为证据不足、状态待判或属于恢复/保护事件而 hold。

### family

`family_type` 是候选类型家族，例如：

```text
fam.server.cpu.compute_fault
fam.net.port.congestion
fam.dci.power.mains_input.abnormal
```

它回答：

> 这批 candidate 和原始规则在人工审核时属于哪一组？

family 是审核分组概念，不进入传播关系。一个 family 可以包含多个 candidate，其 `review_status` 表示审核状态，例如 active、pending、blocked、inactive。

### L2 type

`infra.xxx` 是 L2 故障类型本体，例如：

```text
infra.compute.cpu_failure
infra.network.port_congestion
infra.power.ups_output_interrupt
```

它回答：

> 换掉监控系统后，这个故障本体是否仍然成立？

L2 type 用于跨系统建模，是场景、关系、条件和根因传播的载体。

## 对应链路

```text
原始告警规则
  → candidate_fault_type
  → family_type
  → L2 type（infra.xxx）
  → 场景与传播关系
```

不是所有 candidate 都会进入 L2：

- 明确故障本体的 candidate 映射到 L2；
- 证据不足或原因待判的 candidate 保持 hold 或 hold_active；
- recovery / protective 状态事件不建 L2 故障本体；
- 少数传播知识需要的推断型 L2 可以没有 candidate 来源。

## 实际规则示例

### 网络域：端口 CRC 规则

以网络域规则 `netops:20` 为例：

```text
record_uid: netops:20
source_rule_id: 20
rule_name: 【故障】端口CRC默认策略
channel: metric
candidate_fault_type: net.port.crc_error
family_type: fam.net.port.link_quality
l2_type: infra.network.link_quality_degrade
```

完整链路解释：

1. 原始规则是 NetOps 里的 `【故障】端口CRC默认策略`；
2. 这条规则的候选故障入口是 `net.port.crc_error`，表示端口侧 CRC 错误；
3. 该 candidate 属于审核家族 `fam.net.port.link_quality`，用于和其它链路质量类规则一起审核；
4. candidate 映射到 L2 本体 `infra.network.link_quality_degrade`；
5. 该 L2 类型参与链路传播：

```text
infra.network.link_quality_degrade
  ──trigger [same_interface, quality_below_threshold]──▶
infra.network.link_failure
```

同一 L2 类型还有另一条出边：

```text
infra.network.link_quality_degrade
  ──trigger [same_channel_path, channel_quality_threshold_exceeded]──▶
infra.network.channel_quality_degrade
```

因此：

- `netops:20` 是具体监控规则；
- `net.port.crc_error` 是候选故障入口；
- `fam.net.port.link_quality` 是审核分组；
- `infra.network.link_quality_degrade` 是最终 L2 故障本体。

### 服务器域：GPU 温度异常规则

服务器域规则 `cloudbee:1786`：

```text
record_uid: cloudbee:1786
source_rule_id: 1786
rule_name: 带内-gpu-GPU-gpu_MaxTemp_error
channel: agent_metric
candidate_fault_type: server.gpu.hw.fault
family_type: fam.server.accelerator.health_fault
l2_type: infra.compute.accelerator_failure
```

完整链路解释：

1. 原始规则是 CloudBee 的 `带内-gpu-GPU-gpu_MaxTemp_error`；
2. 候选故障入口是 `server.gpu.hw.fault`；
3. 该 candidate 属于 `fam.server.accelerator.health_fault` 审核家族；
4. candidate 映射到 L2 本体 `infra.compute.accelerator_failure`；
5. 该 L2 当前为 terminal，没有出边，是加速器互连故障和显存故障的下游结果。

因此：

- `cloudbee:1786` 是具体监控规则；
- `server.gpu.hw.fault` 是候选故障入口；
- `fam.server.accelerator.health_fault` 是审核分组；
- `infra.compute.accelerator_failure` 是最终 L2 故障本体。

### DCI 域：UPS 输入中断规则

DCI 域规则 `dci:1781`：

```text
record_uid: dci:1781
source_rule_id: 1781
rule_name: 【电力】UPS输入相电压中断
channel: dci_point
candidate_fault_type: dci.power.ups.input_interrupt
family_type: fam.dci.power.ups.fault
l2_type: infra.power.ups_input_interrupt
```

完整链路解释：

1. 原始规则是 DCI 的 `【电力】UPS输入相电压中断`；
2. 候选故障入口是 `dci.power.ups.input_interrupt`；
3. 该 candidate 属于 `fam.dci.power.ups.fault` 审核家族；
4. candidate 映射到 L2 本体 `infra.power.ups_input_interrupt`；
5. 该 L2 参与供电传播：

```text
infra.power.ups_input_interrupt
  ──trigger [ups_no_bypass, battery_runtime_exhausted]──▶
infra.power.ups_output_interrupt
```

因此：

- `dci:1781` 是具体监控规则；
- `dci.power.ups.input_interrupt` 是候选故障入口；
- `fam.dci.power.ups.fault` 是审核分组；
- `infra.power.ups_input_interrupt` 是最终 L2 故障本体。

## 区别总结

| 层 | 示例 | 回答的问题 | 是否最终本体 | 是否进入传播 |
|---|---|---|---|---|
| 原始规则 | `netops:20` / `cloudbee:1786` / `dci:1781` | 哪条监控策略触发告警 | 否 | 否 |
| candidate | `net.port.crc_error` | 规则指向哪个候选故障入口 | 否 | 否 |
| family | `fam.net.port.link_quality` | 审核时归为哪组规则 | 否 | 否 |
| L2 type | `infra.network.link_quality_degrade` | 换系统后仍成立的故障本体是什么 | 是 | 是 |

## 证据状态

当前 L2 类型与传播关系仍为：

```text
status = draft
evidence_basis = expert_hypothesis
incident_support_count = 0
```

结论目录中的这些类型和关系尚未经真实事故验证。
