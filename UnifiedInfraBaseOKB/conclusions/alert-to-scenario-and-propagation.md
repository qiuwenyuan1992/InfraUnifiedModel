# 告警到场景与传播结论

## 溯源链路

规则级溯源固定为：

```text
record_uid / source_rule_id
→ rule_name
→ candidate_fault_type
→ family_type
→ l2_type
→ semantic_role
→ scenario_ids
→ relation_ids
→ relation_conditions
→ evidence_basis
→ incident_support_count
→ raw_ref
```

权威文件：`generated/review/l2_alert_lineage.csv`

该文件包含 885 条生产规则，覆盖：

- 83 个有告警来源的 L2 类型；
- 111 个映射到 L2 的 candidate 类型；
- 每条规则的原始引用；
- 每条规则对应的场景与出边条件。

## 对象域规模

| 对象域 | L2 类型 | candidate | 生产规则 |
|---|---:|---:|---:|
| 计算部件 | 16 | 18 | 384 |
| 存储 | 9 | 12 | 181 |
| 供电 | 19 | 23 | 148 |
| 制冷与环境 | 9 | 11 | 60 |
| 链路与光模块 | 6 | 13 | 36 |
| 通道与可达性 | 3 | 4 | 32 |
| 网络控制与服务 | 21 | 28 | 41 |
| 管理面与观测 | 1 | 2 | 3 |

另有一个推断型 L2 类型 `infra.cooling.liquid_loop_degrade`，candidate 为 0、规则为 0，用于承接液冷能力下降的传播知识。

## 场景与主链

| 场景 | Trigger 主链 |
|---|---|
| `sc_power_chain` | 市电中断 → UPS 输入中断 → UPS 输出中断 → 机柜双路掉电 → 设备掉电 |
| `sc_ups_battery_runtime` | 市电中断 → UPS 输入中断 → UPS 输出中断 |
| `sc_rack_pdu_redundancy` | 机柜双路掉电 → 设备掉电；机柜单路掉电 → 供电冗余丢失 |
| `sc_server_psu_redundancy` | PSU 故障/掉件 → 供电冗余丢失 |
| `sc_network_device_power` | PSU 故障 → 设备掉电 → 节点不可达 |
| `sc_link_reachability` | 光模块健康劣化 → 链路质量劣化 → 链路中断 → 通道不可达 → 节点不可达 |
| `sc_network_card_to_link` | 网络板卡故障 → 链路中断 → 通道不可达 |
| `sc_port_congestion_quality` | 端口拥塞 → 链路质量劣化 → 通道质量劣化 |
| `sc_link_flapping_routing` | 链路震荡 → 控制面会话故障 → 路由协议故障 → 通道不可达 |
| `sc_switching_control_reachability` | 二层控制故障 → 通道不可达 |
| `sc_forwarding_table_reachability` | 转发表故障 → 通道不可达 |
| `sc_firewall_ha_tunnel_failure` | 防火墙 HA 故障 → 防火墙隧道故障 |
| `sc_wdm_service_failure` | WDM 硬件/线路/端口/保护异常 → WDM 业务故障 → 通道不可达 |
| `sc_storage_raid_io_failure` | RAID 控制器故障 → 存储 I/O 路径异常 |
| `sc_accelerator_interconnect_failure` | 加速器互连劣化 → 互连故障 → 加速器故障 |
| `sc_cooling_to_overheat` | 冷机故障 → 机房环境异常 |
| `sc_cdu_liquid_loop` | 液冷泵故障/过滤器压差异常 → 液冷回路劣化 |
| `sc_memory_ecc_to_failure` | 无 trigger 主链；ECC 与掉件均为风险或指示标注 |
| `sc_component_degradation` | 无 trigger 主链；盘与内存劣化均为风险标注 |
| `sc_diesel_backup` | 无 trigger 主链；柴发燃油异常为 UPS 输出中断风险 |
| `sc_management_observation_gap` | 无 trigger 主链；管理通道故障指示观测缺失 |

## 无场景类型

以下类型有告警来源但当前不进入任何场景：

- `infra.compute.cpu_failure`
- `infra.compute.cmos_failure`
- `infra.compute.memory_capacity_pressure`
- `infra.storage.disk_capacity_pressure`
- `infra.power.rack_capacity_pressure`
- `infra.power.facility_supply_degrade`
- `infra.power.ups_output_quality_degrade`
- `infra.network.clock_failure`
- `infra.network.multicast_service_failure`
- `infra.network.policy_resource_pressure`
- `infra.network.firewall_session_pressure`
- `infra.network.vpn_capacity_pressure`

这些类型的 `scenario_ids` 为空。空值表示当前没有场景归属，不表示类型无效，也不表示已排除。

## 规则分布

| 来源域 | 规则数 |
|---|---:|
| server | 727 |
| network | 103 |
| dci | 55 |

## 证据结论

- 所有规则级溯源均带 `raw_ref`。
- 所有 L2 类型仍为 `draft`。
- 所有 L2 类型 `incident_support_count=0`。
- 所有传播关系仍为 `expert_hypothesis`。
- 结构 fixture 不增加真实事故支持计数。
