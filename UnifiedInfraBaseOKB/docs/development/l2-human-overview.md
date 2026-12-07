# BaseOKB L2 人读总览

> 状态：这是 `l2_draft_v0.1` 结构基线。类型与关系来自告警规则和专家假设，所有 `incident_support_count=0`，尚未经真实事故验证。

## 总规模

- 84 个 L2 draft 类型，其中 83 个来自告警规则，1 个为推断型 `liquid_loop_degrade`。
- 166 个 candidate 类型：111 个映射 L2，16 个 hold_active，26 个 hold，13 个状态事件。
- 885 条生产规则进入当前统计。
- 21 个场景；场景是类型图的切片，权威关系在 `model/l2_relations.json`。
- 69 条共享关系：41 条 trigger 用于根因传播，21 条 risk、7 条 indicate 仅作标注。
- 80 个条件，均登记证据要求，默认 `unevaluated`。
- 4 个显式类型缺口，未混入 84 个 L2 类型。
- 25 个 fixture：23 个结构正例通过，2 个条件负例按预期失败；这不代表真实事故验证。

语义角色 `root / intermediate / terminal / risk_only / isolated_by_design` 仅表示当前关系覆盖和审核位置，不代表已确认根因、物理层级或故障严重度。

## 八个对象域

### 计算部件

包含 16 个 L2 类型、18 个 candidate、384 条规则、4 条 trigger 出边。CPU、内存、主板、总线、网卡、加速器与显存等服务器部件。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.compute.accelerator_failure`<br>加速器硬件故障 | server.gpu.hw.fault | 93 | terminal | sc_accelerator_interconnect_failure | - |
| `infra.compute.accelerator_health_degrade`<br>加速器健康劣化 | server.accelerator.npu.health.degrade | 1 | risk_only | sc_accelerator_interconnect_failure | `indicate` → `infra.compute.accelerator_interconnect_degrade`（`rel_accelerator_health_001`，条件：same_accelerator_or_context） |
| `infra.compute.accelerator_interconnect_degrade`<br>加速器互连劣化 | server.gpu.nvlink.optical.power.abnormal | 6 | root | sc_accelerator_interconnect_failure | `trigger` → `infra.compute.accelerator_interconnect_failure`（`rel_accelerator_001`，条件：same_interconnect|interconnect_failure_threshold） |
| `infra.compute.accelerator_interconnect_failure`<br>加速器互连故障 | server.gpu.interconnect.link.fail | 9 | intermediate | sc_accelerator_interconnect_failure | `trigger` → `infra.compute.accelerator_failure`（`rel_accelerator_002`，条件：same_accelerator|interconnect_redundancy_exhausted） |
| `infra.compute.accelerator_memory_ecc_error`<br>加速器显存 ECC 错误 | server.gpu.memory.ce.high<br>server.gpu.memory.ue | 10 | risk_only | sc_accelerator_interconnect_failure | `risk` → `infra.compute.accelerator_memory_failure`（`rel_accelerator_003`，条件：ecc_rate_growth） |
| `infra.compute.accelerator_memory_failure`<br>加速器显存故障 | server.gpu.memory.hw_error | 33 | root | sc_accelerator_interconnect_failure | `trigger` → `infra.compute.accelerator_failure`（`rel_accelerator_004`，条件：same_accelerator|accelerator_function_impacted） |
| `infra.compute.bus_failure`<br>系统总线故障 | server.mainboard.bus.fault | 5 | risk_only | sc_component_degradation | - |
| `infra.compute.cmos_failure`<br>CMOS 故障 | server.mainboard_cmos.fault | 6 | isolated_by_design | - | - |
| `infra.compute.cpu_failure`<br>CPU 故障 | server.cpu.fault | 56 | isolated_by_design | - | - |
| `infra.compute.mainboard_failure`<br>主板故障 | server.mainboard.fault | 14 | risk_only | sc_component_degradation | `indicate` → `infra.compute.bus_failure`（`rel_bus_001`，条件：same_mainboard） |
| `infra.compute.memory_capacity_pressure`<br>内存容量压力 | server.memory.capacity.high | 1 | isolated_by_design | - | - |
| `infra.compute.memory_ecc_error`<br>内存 ECC 错误 | server.memory.ce.high<br>server.memory.ue | 60 | risk_only | sc_component_degradation<br>sc_memory_ecc_to_failure | `risk` → `infra.compute.memory_failure`（`rel_component_002`，条件：ecc_rate_growth） |
| `infra.compute.memory_failure`<br>内存故障 | server.memory.hw.fault | 77 | risk_only | sc_component_degradation<br>sc_memory_ecc_to_failure | - |
| `infra.compute.memory_slot_loss`<br>内存掉件 | server.memory.slot_loss | 1 | risk_only | sc_memory_ecc_to_failure | `indicate` → `infra.compute.memory_failure`（`rel_memory_002`，条件：same_dimm_slot） |
| `infra.compute.nic_failure`<br>网卡故障 | server.nic.hw_or_link.fault | 11 | root | sc_network_card_to_link | `trigger` → `infra.network.link_failure`（`rel_nic_001`，条件：same_interface） |
| `infra.compute.nic_slot_loss`<br>网卡掉件 | server.nic.slot_loss | 1 | risk_only | sc_network_card_to_link | `indicate` → `infra.compute.nic_failure`（`rel_nic_slot_001`，条件：same_nic_slot） |

### 存储

包含 9 个 L2 类型、12 个 candidate、181 条规则、3 条 trigger 出边。物理盘、槽位、扩展柜、RAID 控制器/电池与存储 I/O 路径。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.storage.disk_capacity_pressure`<br>磁盘容量压力 | server.storage.disk.capacity.low | 1 | isolated_by_design | - | - |
| `infra.storage.disk_degrade`<br>物理盘劣化 | server.storage.disk.health.anomaly<br>server.storage.disk.lifetime.high<br>server.storage.disk.media_or_write.anomaly<br>server.storage.disk.smart.anomaly | 13 | risk_only | sc_component_degradation<br>sc_storage_raid_io_failure | `risk` → `infra.storage.disk_failure`（`rel_component_001`，条件：media_error_growth） |
| `infra.storage.disk_failure`<br>物理盘故障 | server.storage.disk.hw.fault | 106 | root | sc_component_degradation<br>sc_storage_raid_io_failure | `trigger` → `infra.storage.io_path_abnormal`（`rel_storage_002`，条件：array_redundancy_exhausted） |
| `infra.storage.disk_health_abnormal`<br>物理盘健康异常 | server.storage.disk.predictive_failure | 12 | risk_only | sc_storage_raid_io_failure | `risk` → `infra.storage.disk_failure`（`rel_disk_predictive_failure_001`，条件：predictive_failure_confirmed|failure_indicator_worsening） |
| `infra.storage.disk_slot_loss`<br>物理盘掉件 | server.storage.disk.slot_loss | 1 | risk_only | sc_storage_raid_io_failure | `indicate` → `infra.storage.disk_failure`（`rel_storage_003`，条件：same_disk_slot） |
| `infra.storage.enclosure_failure`<br>存储扩展柜故障 | server.storage.enclosure.fault | 2 | root | sc_storage_raid_io_failure | `trigger` → `infra.storage.io_path_abnormal`（`rel_enclosure_001`，条件：same_enclosure|enclosure_member_access_loss） |
| `infra.storage.io_path_abnormal`<br>存储 I/O 路径异常 | server.storage.disk.io_error | 18 | terminal | sc_storage_raid_io_failure | - |
| `infra.storage.raid_battery_failure`<br>RAID 电池故障 | server.storage.raid.bbu.abnormal | 9 | risk_only | sc_storage_raid_io_failure | `risk` → `infra.storage.io_path_abnormal`（`rel_storage_005`，条件：write_cache_degraded） |
| `infra.storage.raid_controller_failure`<br>RAID 控制器故障 | server.storage.raid.controller.fault | 19 | root | sc_storage_raid_io_failure | `trigger` → `infra.storage.io_path_abnormal`（`rel_storage_004`，条件：same_storage_path） |

### 供电

包含 19 个 L2 类型、23 个 candidate、148 条规则、9 条 trigger 出边。市电、柴发、UPS、PDU、PSU、设备掉电与供电冗余。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.power.battery_capacity_pressure`<br>UPS 电池容量压力 | dci.power.ups.battery_soc.low | 1 | risk_only | sc_ups_battery_runtime | `risk` → `infra.power.ups_output_interrupt`（`rel_ups_battery_003`，条件：capacity_below_runtime_requirement） |
| `infra.power.battery_degrade`<br>UPS 电池劣化 | dci.power.ups.battery_cell_temperature.abnormal<br>dci.power.ups.battery_voltage.abnormal | 3 | risk_only | sc_ups_battery_runtime | `risk` → `infra.power.ups_output_interrupt`（`rel_ups_battery_004`，条件：battery_health_below_threshold） |
| `infra.power.device_module_degrade`<br>设备电源模块劣化 | server.psu.warning | 7 | risk_only | sc_server_psu_redundancy | `risk` → `infra.power.device_module_failure`（`rel_server_psu_005`，条件：degrade_worsening） |
| `infra.power.device_module_failure`<br>设备电源模块故障 | server.psu.fault<br>net.device.psu.fault | 77 | root | sc_network_device_power<br>sc_server_psu_redundancy | `trigger` → `infra.power.redundancy_loss`（`rel_server_psu_001`，条件：same_device|redundant_psu）<br>`trigger` → `infra.power.device_power_loss`（`rel_net_power_001`，条件：same_device|psu_redundancy_exhausted） |
| `infra.power.device_module_health_abnormal`<br>设备电源模块健康异常 | server.psu.predictive_failure | 2 | risk_only | sc_server_psu_redundancy | `risk` → `infra.power.device_module_failure`（`rel_server_psu_004`，条件：health_declining） |
| `infra.power.device_module_slot_loss`<br>设备电源模块掉件 | server.psu.slot_loss | 1 | root | sc_server_psu_redundancy | `trigger` → `infra.power.redundancy_loss`（`rel_server_psu_002`，条件：same_device|redundant_psu） |
| `infra.power.device_power_loss`<br>设备掉电 | server.system.power_loss<br>dci.liquid_cooling.cdu.power.abnormal | 10 | intermediate | sc_cdu_liquid_loop<br>sc_diesel_backup<br>sc_network_device_power<br>sc_power_chain<br>sc_rack_pdu_redundancy<br>sc_server_psu_redundancy | `trigger` → `infra.network.node_reachability_failure`（`rel_net_power_002`，条件：node_is_same_device|independent_data_plane_or_multi_probe_failure） |
| `infra.power.device_powergood_abnormal`<br>设备 PowerGood 信号异常 | server.psu.powergood.abnormal | 1 | risk_only | sc_network_device_power | `indicate` → `infra.power.device_power_loss`（`rel_powergood_power_loss_001`，条件：power_output_abnormal） |
| `infra.power.device_rail_abnormal`<br>设备供电轨异常 | server.power.voltage.abnormal | 7 | risk_only | sc_network_device_power | `risk` → `infra.power.device_power_loss`（`rel_net_power_003`，条件：rail_abnormal_sustained） |
| `infra.power.facility_supply_degrade`<br>机房供电源劣化 | dci.power.mains_input.voltage_abnormal | 2 | isolated_by_design | - | - |
| `infra.power.facility_supply_interrupt`<br>机房供电源中断 | dci.power.mains_input.supply_interrupt<br>dci.power.transformer.supply_interrupt | 4 | root | sc_diesel_backup<br>sc_power_chain<br>sc_ups_battery_runtime | `trigger` → `infra.power.ups_input_interrupt`（`rel_power_001`，条件：same_power_path） |
| `infra.power.generator_fuel_level_abnormal`<br>柴发燃油液位异常 | dci.power.diesel_fuel_level.abnormal | 1 | risk_only | sc_diesel_backup | `risk` → `infra.power.ups_output_interrupt`（`rel_diesel_002`，条件：fuel_below_runtime_requirement） |
| `infra.power.rack_capacity_pressure`<br>机柜供电容量压力 | dci.power.rack_current.overload | 16 | isolated_by_design | - | - |
| `infra.power.rack_power_loss`<br>机柜双路掉电 | dci.rack_pdu.dual_power_loss | 3 | intermediate | sc_power_chain<br>sc_rack_pdu_redundancy | `trigger` → `infra.power.device_power_loss`（`rel_power_004`，条件：same_rack） |
| `infra.power.rack_power_redundancy_loss`<br>机柜单路掉电 | dci.rack_pdu.single_power_loss | 6 | root | sc_rack_pdu_redundancy | `trigger` → `infra.power.redundancy_loss`（`rel_rack_pdu_001`，条件：device_fed_by_pdu|device_has_redundant_feeds） |
| `infra.power.redundancy_loss`<br>供电冗余丢失 | server.redundancy.lost | 2 | terminal | sc_rack_pdu_redundancy<br>sc_server_psu_redundancy | `risk` → `infra.power.device_power_loss`（`rel_server_psu_003`，条件：remaining_psu_failed） |
| `infra.power.ups_input_interrupt`<br>UPS 输入中断 | dci.power.ups.input_interrupt | 2 | intermediate | sc_power_chain<br>sc_ups_battery_runtime | `trigger` → `infra.power.ups_output_interrupt`（`rel_power_002`，条件：ups_no_bypass|battery_runtime_exhausted） |
| `infra.power.ups_output_interrupt`<br>UPS 输出中断 | dci.power.ups.output_interrupt | 2 | intermediate | sc_diesel_backup<br>sc_power_chain<br>sc_ups_battery_runtime | `trigger` → `infra.power.rack_power_loss`（`rel_power_003`，条件：dual_pdu_fed_by_this_ups|dual_power_path_unavailable） |
| `infra.power.ups_output_quality_degrade`<br>UPS 输出质量劣化 | dci.power.ups.output_frequency.abnormal | 1 | isolated_by_design | - | - |

### 制冷与环境

包含 9 个 L2 类型、11 个 candidate、60 条规则、3 条 trigger 出边。冷机、机房环境、风扇、液冷泵、过滤器、漏液与过热风险。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.cooling.chiller_capacity_pressure`<br>冷机容量压力 | dci.cooling.chiller.load.high | 1 | risk_only | sc_cooling_to_overheat | `risk` → `infra.cooling.environment_abnormal`（`rel_cooling_002`，条件：capacity_near_limit） |
| `infra.cooling.chiller_failure`<br>冷机故障 | dci.cooling.chiller.fault | 1 | root | sc_cooling_to_overheat | `trigger` → `infra.cooling.environment_abnormal`（`rel_cooling_001`，条件：cooling_redundancy_exhausted） |
| `infra.cooling.environment_abnormal`<br>机房环境异常 | dci.cooling.cold_aisle.humidity.abnormal<br>dci.cooling.cold_aisle.temperature.abnormal | 6 | terminal | sc_cooling_to_overheat | `risk` → `infra.thermal.component_overheat`（`rel_cooling_003`，条件：temperature_trend_rising） |
| `infra.cooling.fan_failure`<br>风扇故障 | server.fan.fault<br>net.device.fan.fault | 46 | risk_only | sc_cooling_to_overheat | `risk` → `infra.observation.thermal_effect_pending`（`rel_fan_001`，条件：cooling_redundancy_exhausted） |
| `infra.cooling.filter_pressure_drop_abnormal`<br>液冷过滤器压差异常 | dci.liquid_cooling.cdu.filter.pressure_drop.abnormal | 1 | root | sc_cdu_liquid_loop | `trigger` → `infra.cooling.liquid_loop_degrade`（`rel_filter_001`，条件：same_liquid_loop） |
| `infra.cooling.liquid_loop_degrade`<br>液冷回路劣化 | 推断型 | 0 | terminal | sc_cdu_liquid_loop | `risk` → `infra.observation.thermal_effect_pending`（`rel_cdu_002`，条件：cooling_capacity_insufficient） |
| `infra.cooling.liquid_pump_failure`<br>液冷循环泵故障 | dci.liquid_cooling.cdu.pump.fault | 1 | root | sc_cdu_liquid_loop | `trigger` → `infra.cooling.liquid_loop_degrade`（`rel_cdu_001`，条件：same_liquid_loop） |
| `infra.liquid.leakage`<br>液体泄漏 | server.liquid.leakage<br>dci.liquid_cooling.cdu.leakage | 3 | risk_only | sc_cdu_liquid_loop | `risk` → `infra.power.device_power_loss`（`rel_cdu_003`，条件：leakage_protection_failed|leakage_near_power_path） |
| `infra.thermal.component_overheat`<br>部件温度异常 | net.device.temperature.high | 1 | risk_only | sc_cooling_to_overheat | - |

### 链路与光模块

包含 6 个 L2 类型、13 个 candidate、36 条规则、7 条 trigger 出边。端口拥塞、链路质量、链路中断/震荡与光模块。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.network.link_failure`<br>链路中断 | server.nic.link.down<br>net.port.down | 3 | intermediate | sc_link_reachability<br>sc_network_card_to_link<br>sc_switching_control_reachability | `trigger` → `infra.network.channel_reachability_failure`（`rel_link_003`，条件：in_channel_path） |
| `infra.network.link_instability`<br>链路震荡 | net.port.flapping | 2 | root | sc_link_flapping_routing<br>sc_network_card_to_link | `risk` → `infra.network.link_failure`（`rel_card_003`，条件：flapping_sustained）<br>`trigger` → `infra.network.control_plane_session_failure`（`rel_flap_route_001`，条件：same_link） |
| `infra.network.link_quality_degrade`<br>链路质量劣化 | server.nic.link.crc_error<br>server.nic.link.signal_quality.abnormal<br>net.link.bit_error_rate.high<br>net.port.crc_error<br>net.port.drop.high | 19 | intermediate | sc_link_reachability<br>sc_port_congestion_quality | `trigger` → `infra.network.link_failure`（`rel_link_002`，条件：same_interface|quality_below_threshold）<br>`trigger` → `infra.network.channel_quality_degrade`（`rel_congestion_002`，条件：same_channel_path|channel_quality_threshold_exceeded） |
| `infra.network.optical_module_failure`<br>光模块故障 | server.nic.optical_module.fail | 6 | root | sc_link_reachability | `trigger` → `infra.network.link_failure`（`rel_optical_failure_001`，条件：same_interface） |
| `infra.network.optical_module_health_degrade`<br>光模块健康劣化 | server.nic.optical_module.voltage.abnormal<br>net.optical.performance.abnormal | 2 | root | sc_link_reachability | `trigger` → `infra.network.link_quality_degrade`（`rel_link_001`，条件：same_interface） |
| `infra.network.port_congestion`<br>端口拥塞 | net.port.queue_drop.high<br>net.qos.drop.high | 4 | root | sc_port_congestion_quality | `trigger` → `infra.network.link_quality_degrade`（`rel_congestion_001`，条件：same_port） |

### 通道与可达性

包含 3 个 L2 类型、4 个 candidate、32 条规则、1 条 trigger 出边。通道质量、通道不可达、节点不可达与承载路径影响。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.network.channel_quality_degrade`<br>通道传输质量劣化 | net.line.latency.high<br>net.line.packet_loss.high | 4 | terminal | sc_port_congestion_quality | `risk` → `infra.network.channel_reachability_failure`（`rel_congestion_003`，条件：loss_rate_severe） |
| `infra.network.channel_reachability_failure`<br>通道可达性故障 | net.line.reachability.fail | 14 | intermediate | sc_forwarding_table_reachability<br>sc_link_flapping_routing<br>sc_link_reachability<br>sc_network_card_to_link<br>sc_port_congestion_quality<br>sc_switching_control_reachability<br>sc_wdm_service_failure | `trigger` → `infra.network.node_reachability_failure`（`rel_link_004`，条件：all_channels_down） |
| `infra.network.node_reachability_failure`<br>节点可达性故障 | net.reachability.probe.fail | 14 | terminal | sc_link_reachability<br>sc_network_device_power | - |

### 网络控制与服务

包含 21 个 L2 类型、28 个 candidate、41 条规则、14 条 trigger 出边。BFD、路由协议、二层控制、转发表、防火墙、VPN/NAT、IP 冲突、WDM、组播与时钟。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.network.card_failure`<br>网络板卡故障 | net.card.fault | 3 | root | sc_network_card_to_link | `trigger` → `infra.network.link_failure`（`rel_card_001`，条件：same_card） |
| `infra.network.clock_failure`<br>网络设备时钟故障 | net.device.clock.abnormal | 1 | isolated_by_design | - | - |
| `infra.network.control_plane_resource_pressure`<br>控制面资源压力 | net.device.cpu.high<br>net.device.memory.high | 11 | risk_only | sc_forwarding_table_reachability | `risk` → `infra.network.forwarding_table_failure`（`rel_forward_002`，条件：resource_pressure_sustained） |
| `infra.network.control_plane_session_failure`<br>控制面会话故障 | net.protocol.bfd.down | 1 | intermediate | sc_link_flapping_routing | `trigger` → `infra.network.routing_protocol_failure`（`rel_flap_route_002`，条件：bfd_monitoring_binding） |
| `infra.network.firewall_ha_failure`<br>防火墙 HA 故障 | net.firewall.ha.state.abnormal | 1 | root | sc_firewall_ha_tunnel_failure | `trigger` → `infra.network.firewall_tunnel_failure`（`rel_firewall_ha_001`，条件：same_firewall_ha_pair|ha_failover_failed_or_both_nodes_unavailable|tunnel_dependency） |
| `infra.network.firewall_session_pressure`<br>防火墙会话压力 | net.firewall.session.create_rate.high<br>net.firewall.session.total.high | 2 | isolated_by_design | - | - |
| `infra.network.firewall_tunnel_failure`<br>防火墙隧道故障 | net.firewall.tunnel.abnormal | 1 | terminal | sc_firewall_ha_tunnel_failure | - |
| `infra.network.forwarding_table_failure`<br>转发表故障 | net.mac_table.abnormal<br>net.routing.table.abnormal | 2 | root | sc_forwarding_table_reachability | `trigger` → `infra.network.channel_reachability_failure`（`rel_forward_001`，条件：in_channel_path|affected_prefix_or_destination|forwarding_loss_confirmed） |
| `infra.network.ip_address_conflict`<br>IP 地址冲突 | net.ip.conflict | 1 | root | sc_link_reachability | `trigger` → `infra.network.channel_reachability_failure`（`rel_ip_conflict_channel_001`，条件：same_address_domain|in_channel_path|traffic_impact） |
| `infra.network.multicast_service_failure`<br>组播服务故障 | net.multicast.abnormal | 1 | isolated_by_design | - | - |
| `infra.network.nat_service_failure`<br>NAT 服务故障 | net.nat.service.abnormal | 1 | root | sc_link_reachability | `trigger` → `infra.network.channel_reachability_failure`（`rel_nat_service_channel_001`，条件：nat_dependency|in_channel_path|translation_failure） |
| `infra.network.policy_resource_pressure`<br>策略资源压力 | net.acl.resource.exhausted | 1 | isolated_by_design | - | - |
| `infra.network.routing_protocol_failure`<br>路由协议故障 | net.protocol.bgp.peer.abnormal<br>net.protocol.isis.neighbor.abnormal<br>net.protocol.ospf.neighbor.abnormal | 5 | intermediate | sc_link_flapping_routing | `trigger` → `infra.network.channel_reachability_failure`（`rel_flap_route_003`，条件：route_path_affected|in_channel_path） |
| `infra.network.switching_control_failure`<br>二层与冗余控制故障 | net.protocol.m_lag.abnormal<br>net.protocol.stp.abnormal<br>net.stack.abnormal | 3 | root | sc_switching_control_reachability | `trigger` → `infra.network.channel_reachability_failure`（`rel_switch_001`，条件：forwarding_path_affected|in_channel_path）<br>`risk` → `infra.network.link_failure`（`rel_switch_002`，条件：member_link_blocked） |
| `infra.network.vpn_capacity_pressure`<br>VPN 容量压力 | net.vpn.traffic.high | 1 | isolated_by_design | - | - |
| `infra.network.vpn_service_failure`<br>VPN 服务故障 | net.vpn.state.abnormal | 1 | root | sc_link_reachability | `trigger` → `infra.network.channel_reachability_failure`（`rel_vpn_service_channel_001`，条件：vpn_dependency|in_channel_path|vpn_instance_or_tunnel_down） |
| `infra.network.wdm_hardware_failure`<br>波分硬件故障 | net.wdm.hardware.fault | 1 | root | sc_wdm_service_failure | `trigger` → `infra.network.wdm_service_failure`（`rel_wdm_001`，条件：same_wdm_system） |
| `infra.network.wdm_line_failure`<br>波分线路故障 | net.wdm.line.fault | 1 | root | sc_wdm_service_failure | `trigger` → `infra.network.wdm_service_failure`（`rel_wdm_002`，条件：same_wdm_line） |
| `infra.network.wdm_port_failure`<br>波分端口故障 | net.wdm.port.fault | 1 | root | sc_wdm_service_failure | `trigger` → `infra.network.wdm_service_failure`（`rel_wdm_003`，条件：same_wdm_port） |
| `infra.network.wdm_protection_abnormal`<br>波分保护异常 | net.wdm.protection_switch.abnormal | 1 | root | sc_wdm_service_failure | `trigger` → `infra.network.wdm_service_failure`（`rel_wdm_004`，条件：protection_failed） |
| `infra.network.wdm_service_failure`<br>波分业务故障 | net.wdm.service.abnormal | 1 | intermediate | sc_wdm_service_failure | `trigger` → `infra.network.channel_reachability_failure`（`rel_wdm_005`，条件：same_channel） |

### 管理面与观测

包含 1 个 L2 类型、2 个 candidate、3 条规则、0 条 trigger 出边。管理通道故障与观测缺失/热效应标注。

| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |
|---|---|---:|---|---|---|
| `infra.management.channel_failure`<br>管理通道故障 | net.management.snmp.abnormal<br>dci.liquid_cooling.cdu.communication.abnormal | 3 | risk_only | sc_management_observation_gap | `indicate` → `infra.observation.visibility_loss`（`rel_management_001`，条件：management_plane_only） |

## 横切视图：风险、容量与预测性健康

该视图不是新的本体域，类型仍归属上述对象域。这里按语义角色或状态展示风险类类型，汇总时不重复计入对象域数量。

| L2 类型 | 对象域 | 语义角色 | 说明 |
|---|---|---|---|
| `infra.compute.accelerator_health_degrade` | 计算部件 | risk_only | 加速器健康劣化 |
| `infra.compute.accelerator_interconnect_degrade` | 计算部件 | root | 加速器互连劣化 |
| `infra.compute.memory_capacity_pressure` | 计算部件 | isolated_by_design | 内存容量压力 |
| `infra.cooling.chiller_capacity_pressure` | 制冷与环境 | risk_only | 冷机容量压力 |
| `infra.cooling.filter_pressure_drop_abnormal` | 制冷与环境 | root | 液冷过滤器压差异常 |
| `infra.cooling.liquid_loop_degrade` | 制冷与环境 | terminal | 液冷回路劣化 |
| `infra.network.channel_quality_degrade` | 通道与可达性 | terminal | 通道传输质量劣化 |
| `infra.network.control_plane_resource_pressure` | 网络控制与服务 | risk_only | 控制面资源压力 |
| `infra.network.firewall_session_pressure` | 网络控制与服务 | isolated_by_design | 防火墙会话压力 |
| `infra.network.link_quality_degrade` | 链路与光模块 | intermediate | 链路质量劣化 |
| `infra.network.optical_module_health_degrade` | 链路与光模块 | root | 光模块健康劣化 |
| `infra.network.policy_resource_pressure` | 网络控制与服务 | isolated_by_design | 策略资源压力 |
| `infra.network.vpn_capacity_pressure` | 网络控制与服务 | isolated_by_design | VPN 容量压力 |
| `infra.power.battery_capacity_pressure` | 供电 | risk_only | UPS 电池容量压力 |
| `infra.power.battery_degrade` | 供电 | risk_only | UPS 电池劣化 |
| `infra.power.device_module_degrade` | 供电 | risk_only | 设备电源模块劣化 |
| `infra.power.device_module_health_abnormal` | 供电 | risk_only | 设备电源模块健康异常 |
| `infra.power.facility_supply_degrade` | 供电 | isolated_by_design | 机房供电源劣化 |
| `infra.power.rack_capacity_pressure` | 供电 | isolated_by_design | 机柜供电容量压力 |
| `infra.power.ups_output_quality_degrade` | 供电 | isolated_by_design | UPS 输出质量劣化 |
| `infra.storage.disk_capacity_pressure` | 存储 | isolated_by_design | 磁盘容量压力 |
| `infra.storage.disk_degrade` | 存储 | risk_only | 物理盘劣化 |
| `infra.storage.disk_health_abnormal` | 存储 | risk_only | 物理盘健康异常 |

## 场景索引

| 场景 | 名称 | 涉及类型数 | 关系数 | Trigger 主链 | 语义 |
|---|---|---:|---:|---|---|
| `sc_accelerator_interconnect_failure` | 加速器互连故障 | 6 | 5 | `infra.compute.accelerator_interconnect_degrade` → `infra.compute.accelerator_interconnect_failure` → `infra.compute.accelerator_failure`<br>`infra.compute.accelerator_memory_failure` → `infra.compute.accelerator_failure` | 加速器互连劣化导致互连故障，并进一步影响加速器硬件故障。 |
| `sc_cdu_liquid_loop` | CDU 液冷回路 | 6 | 4 | `infra.cooling.filter_pressure_drop_abnormal` → `infra.cooling.liquid_loop_degrade`<br>`infra.cooling.liquid_pump_failure` → `infra.cooling.liquid_loop_degrade` | 液冷循环泵故障导致液冷回路劣化，漏液带来设备掉电风险。 |
| `sc_component_degradation` | 部件劣化风险 | 6 | 3 | - | 物理盘劣化与内存 ECC 错误只作为故障风险标注，不参与因果遍历。 |
| `sc_cooling_to_overheat` | 制冷不足到过热风险 | 6 | 4 | `infra.cooling.chiller_failure` → `infra.cooling.environment_abnormal` | 冷机故障或容量不足导致机房环境异常，进一步形成部件过热风险。 |
| `sc_diesel_backup` | 柴发后备风险 | 4 | 1 | - | 柴发燃油异常或启机失败影响后备供电能力，只作为 UPS 输出中断风险，不用跨代 trigger 表达输出中断。 |
| `sc_firewall_ha_tunnel_failure` | 防火墙 HA 到隧道故障 | 2 | 1 | `infra.network.firewall_ha_failure` → `infra.network.firewall_tunnel_failure` | 防火墙 HA 主备切换失败或双节点不可用时，依赖该 HA 对的隧道出现故障。 |
| `sc_forwarding_table_reachability` | 转发表到通道可达性 | 3 | 2 | `infra.network.forwarding_table_failure` → `infra.network.channel_reachability_failure` | 转发表异常影响受影响前缀或目的地的通道可达性；控制面资源压力仅作风险标注。 |
| `sc_link_flapping_routing` | 链路震荡到路由协议 | 4 | 3 | `infra.network.link_instability` → `infra.network.control_plane_session_failure` → `infra.network.routing_protocol_failure` → `infra.network.channel_reachability_failure` | 链路震荡导致 BFD 绑定的控制面会话与路由协议故障，默认影响通道可达性，不直接实体化为节点不可达。 |
| `sc_link_reachability` | 链路与可达性传播 | 9 | 8 | `infra.network.ip_address_conflict` → `infra.network.channel_reachability_failure` → `infra.network.node_reachability_failure`<br>`infra.network.nat_service_failure` → `infra.network.channel_reachability_failure` → `infra.network.node_reachability_failure`<br>`infra.network.optical_module_failure` → `infra.network.link_failure` → `infra.network.channel_reachability_failure` → `infra.network.node_reachability_failure`<br>`infra.network.optical_module_health_degrade` → `infra.network.link_quality_degrade` → `infra.network.link_failure` → `infra.network.channel_reachability_failure` → `infra.network.node_reachability_failure`<br>`infra.network.vpn_service_failure` → `infra.network.channel_reachability_failure` → `infra.network.node_reachability_failure` | 光模块健康劣化导致链路质量下降，进一步导致链路中断、通道不可达和节点不可达。 |
| `sc_management_observation_gap` | 管理通道观测缺口 | 2 | 1 | - | 管理通道故障仅导致观测可见性下降，不直接推出设备故障。 |
| `sc_memory_ecc_to_failure` | 内存 ECC 到内存故障 | 3 | 2 | - | 内存 ECC 错误作为内存故障风险；内存掉件仅指示可能故障，需独立证据才进入内存故障。 |
| `sc_network_card_to_link` | 板卡故障到链路中断 | 6 | 5 | `infra.compute.nic_failure` → `infra.network.link_failure` → `infra.network.channel_reachability_failure`<br>`infra.network.card_failure` → `infra.network.link_failure` → `infra.network.channel_reachability_failure` | 网络板卡故障导致链路中断并影响通道可达性；网卡掉件仅指示可能故障，需独立证据才进入网卡故障。 |
| `sc_network_device_power` | 网络设备电源到可达性 | 5 | 4 | `infra.power.device_module_failure` → `infra.power.device_power_loss` → `infra.network.node_reachability_failure` | 网络设备电源模块故障导致设备掉电，并进一步导致节点不可达。 |
| `sc_port_congestion_quality` | 端口拥塞到通道质量 | 4 | 3 | `infra.network.port_congestion` → `infra.network.link_quality_degrade` → `infra.network.channel_quality_degrade` | 端口拥塞导致链路质量下降，并进一步影响通道质量。 |
| `sc_power_chain` | 供电链路中断 | 5 | 4 | `infra.power.facility_supply_interrupt` → `infra.power.ups_input_interrupt` → `infra.power.ups_output_interrupt` → `infra.power.rack_power_loss` → `infra.power.device_power_loss` | 市电或变压器中断后，沿 UPS 输入、UPS 输出、机柜双路掉电传播到服务器掉电。 |
| `sc_rack_pdu_redundancy` | 机柜 PDU 冗余 | 4 | 2 | `infra.power.rack_power_loss` → `infra.power.device_power_loss`<br>`infra.power.rack_power_redundancy_loss` → `infra.power.redundancy_loss` | PDU 单路掉电导致机柜供电冗余丢失，双路掉电导致设备掉电。 |
| `sc_server_psu_redundancy` | 服务器 PSU 冗余 | 6 | 5 | `infra.power.device_module_failure` → `infra.power.redundancy_loss`<br>`infra.power.device_module_slot_loss` → `infra.power.redundancy_loss` | 服务器 PSU 故障或掉件导致冗余丢失，冗余耗尽后导致设备掉电。 |
| `sc_storage_raid_io_failure` | 存储与 RAID 到 I/O 路径 | 8 | 7 | `infra.storage.disk_failure` → `infra.storage.io_path_abnormal`<br>`infra.storage.enclosure_failure` → `infra.storage.io_path_abnormal`<br>`infra.storage.raid_controller_failure` → `infra.storage.io_path_abnormal` | 物理盘、RAID 控制器或电池异常导致存储 I/O 路径异常。 |
| `sc_switching_control_reachability` | 二层控制到可达性 | 3 | 2 | `infra.network.switching_control_failure` → `infra.network.channel_reachability_failure` | 二层控制异常影响受影响转发路径的通道可达性，节点不可达需要全路径隔离证据。 |
| `sc_ups_battery_runtime` | UPS 电池后备 | 5 | 4 | `infra.power.facility_supply_interrupt` → `infra.power.ups_input_interrupt` → `infra.power.ups_output_interrupt` | 市电中断后 UPS 电池容量和健康状态影响输出中断风险。 |
| `sc_wdm_service_failure` | 波分层故障到业务通道 | 6 | 5 | `infra.network.wdm_hardware_failure` → `infra.network.wdm_service_failure` → `infra.network.channel_reachability_failure`<br>`infra.network.wdm_line_failure` → `infra.network.wdm_service_failure` → `infra.network.channel_reachability_failure`<br>`infra.network.wdm_port_failure` → `infra.network.wdm_service_failure` → `infra.network.channel_reachability_failure`<br>`infra.network.wdm_protection_abnormal` → `infra.network.wdm_service_failure` → `infra.network.channel_reachability_failure` | 波分硬件、线路、端口或保护异常导致波分业务故障，并影响通道可达性。 |

## 共享关系

| 关系 | 类型 | 语义 | 条件 | 场景 | 证据状态 |
|---|---|---|---|---|---|
| `rel_power_001` | `infra.power.facility_supply_interrupt` → `infra.power.ups_input_interrupt` | `trigger` | same_power_path | sc_power_chain<br>sc_ups_battery_runtime | `expert_hypothesis`, support=0 |
| `rel_power_002` | `infra.power.ups_input_interrupt` → `infra.power.ups_output_interrupt` | `trigger` | ups_no_bypass|battery_runtime_exhausted | sc_power_chain<br>sc_ups_battery_runtime | `expert_hypothesis`, support=0 |
| `rel_power_003` | `infra.power.ups_output_interrupt` → `infra.power.rack_power_loss` | `trigger` | dual_pdu_fed_by_this_ups|dual_power_path_unavailable | sc_power_chain | `expert_hypothesis`, support=0 |
| `rel_power_004` | `infra.power.rack_power_loss` → `infra.power.device_power_loss` | `trigger` | same_rack | sc_power_chain<br>sc_rack_pdu_redundancy | `expert_hypothesis`, support=0 |
| `rel_link_001` | `infra.network.optical_module_health_degrade` → `infra.network.link_quality_degrade` | `trigger` | same_interface | sc_link_reachability | `expert_hypothesis`, support=0 |
| `rel_link_002` | `infra.network.link_quality_degrade` → `infra.network.link_failure` | `trigger` | same_interface|quality_below_threshold | sc_link_reachability | `expert_hypothesis`, support=0 |
| `rel_link_003` | `infra.network.link_failure` → `infra.network.channel_reachability_failure` | `trigger` | in_channel_path | sc_link_reachability<br>sc_network_card_to_link | `expert_hypothesis`, support=0 |
| `rel_link_004` | `infra.network.channel_reachability_failure` → `infra.network.node_reachability_failure` | `trigger` | all_channels_down | sc_link_reachability | `expert_hypothesis`, support=0 |
| `rel_component_001` | `infra.storage.disk_degrade` → `infra.storage.disk_failure` | `risk` | media_error_growth | sc_component_degradation<br>sc_storage_raid_io_failure | `expert_hypothesis`, support=0 |
| `rel_component_002` | `infra.compute.memory_ecc_error` → `infra.compute.memory_failure` | `risk` | ecc_rate_growth | sc_component_degradation<br>sc_memory_ecc_to_failure | `expert_hypothesis`, support=0 |
| `rel_ups_battery_003` | `infra.power.battery_capacity_pressure` → `infra.power.ups_output_interrupt` | `risk` | capacity_below_runtime_requirement | sc_ups_battery_runtime | `expert_hypothesis`, support=0 |
| `rel_ups_battery_004` | `infra.power.battery_degrade` → `infra.power.ups_output_interrupt` | `risk` | battery_health_below_threshold | sc_ups_battery_runtime | `expert_hypothesis`, support=0 |
| `rel_rack_pdu_001` | `infra.power.rack_power_redundancy_loss` → `infra.power.redundancy_loss` | `trigger` | device_fed_by_pdu|device_has_redundant_feeds | sc_rack_pdu_redundancy | `expert_hypothesis`, support=0 |
| `rel_server_psu_001` | `infra.power.device_module_failure` → `infra.power.redundancy_loss` | `trigger` | same_device|redundant_psu | sc_server_psu_redundancy | `expert_hypothesis`, support=0 |
| `rel_server_psu_002` | `infra.power.device_module_slot_loss` → `infra.power.redundancy_loss` | `trigger` | same_device|redundant_psu | sc_server_psu_redundancy | `expert_hypothesis`, support=0 |
| `rel_server_psu_003` | `infra.power.redundancy_loss` → `infra.power.device_power_loss` | `risk` | remaining_psu_failed | sc_server_psu_redundancy | `expert_hypothesis`, support=0 |
| `rel_server_psu_004` | `infra.power.device_module_health_abnormal` → `infra.power.device_module_failure` | `risk` | health_declining | sc_server_psu_redundancy | `expert_hypothesis`, support=0 |
| `rel_server_psu_005` | `infra.power.device_module_degrade` → `infra.power.device_module_failure` | `risk` | degrade_worsening | sc_server_psu_redundancy | `expert_hypothesis`, support=0 |
| `rel_cooling_001` | `infra.cooling.chiller_failure` → `infra.cooling.environment_abnormal` | `trigger` | cooling_redundancy_exhausted | sc_cooling_to_overheat | `expert_hypothesis`, support=0 |
| `rel_cooling_002` | `infra.cooling.chiller_capacity_pressure` → `infra.cooling.environment_abnormal` | `risk` | capacity_near_limit | sc_cooling_to_overheat | `expert_hypothesis`, support=0 |
| `rel_cooling_003` | `infra.cooling.environment_abnormal` → `infra.thermal.component_overheat` | `risk` | temperature_trend_rising | sc_cooling_to_overheat | `expert_hypothesis`, support=0 |
| `rel_net_power_001` | `infra.power.device_module_failure` → `infra.power.device_power_loss` | `trigger` | same_device|psu_redundancy_exhausted | sc_network_device_power | `expert_hypothesis`, support=0 |
| `rel_net_power_002` | `infra.power.device_power_loss` → `infra.network.node_reachability_failure` | `trigger` | node_is_same_device|independent_data_plane_or_multi_probe_failure | sc_network_device_power | `expert_hypothesis`, support=0 |
| `rel_net_power_003` | `infra.power.device_rail_abnormal` → `infra.power.device_power_loss` | `risk` | rail_abnormal_sustained | sc_network_device_power | `expert_hypothesis`, support=0 |
| `rel_card_001` | `infra.network.card_failure` → `infra.network.link_failure` | `trigger` | same_card | sc_network_card_to_link | `expert_hypothesis`, support=0 |
| `rel_card_003` | `infra.network.link_instability` → `infra.network.link_failure` | `risk` | flapping_sustained | sc_network_card_to_link | `expert_hypothesis`, support=0 |
| `rel_wdm_001` | `infra.network.wdm_hardware_failure` → `infra.network.wdm_service_failure` | `trigger` | same_wdm_system | sc_wdm_service_failure | `expert_hypothesis`, support=0 |
| `rel_wdm_002` | `infra.network.wdm_line_failure` → `infra.network.wdm_service_failure` | `trigger` | same_wdm_line | sc_wdm_service_failure | `expert_hypothesis`, support=0 |
| `rel_wdm_003` | `infra.network.wdm_port_failure` → `infra.network.wdm_service_failure` | `trigger` | same_wdm_port | sc_wdm_service_failure | `expert_hypothesis`, support=0 |
| `rel_wdm_004` | `infra.network.wdm_protection_abnormal` → `infra.network.wdm_service_failure` | `trigger` | protection_failed | sc_wdm_service_failure | `expert_hypothesis`, support=0 |
| `rel_wdm_005` | `infra.network.wdm_service_failure` → `infra.network.channel_reachability_failure` | `trigger` | same_channel | sc_wdm_service_failure | `expert_hypothesis`, support=0 |
| `rel_storage_002` | `infra.storage.disk_failure` → `infra.storage.io_path_abnormal` | `trigger` | array_redundancy_exhausted | sc_storage_raid_io_failure | `expert_hypothesis`, support=0 |
| `rel_storage_003` | `infra.storage.disk_slot_loss` → `infra.storage.disk_failure` | `indicate` | same_disk_slot | sc_storage_raid_io_failure | `expert_hypothesis`, support=0 |
| `rel_storage_004` | `infra.storage.raid_controller_failure` → `infra.storage.io_path_abnormal` | `trigger` | same_storage_path | sc_storage_raid_io_failure | `expert_hypothesis`, support=0 |
| `rel_storage_005` | `infra.storage.raid_battery_failure` → `infra.storage.io_path_abnormal` | `risk` | write_cache_degraded | sc_storage_raid_io_failure | `expert_hypothesis`, support=0 |
| `rel_accelerator_001` | `infra.compute.accelerator_interconnect_degrade` → `infra.compute.accelerator_interconnect_failure` | `trigger` | same_interconnect|interconnect_failure_threshold | sc_accelerator_interconnect_failure | `expert_hypothesis`, support=0 |
| `rel_accelerator_002` | `infra.compute.accelerator_interconnect_failure` → `infra.compute.accelerator_failure` | `trigger` | same_accelerator|interconnect_redundancy_exhausted | sc_accelerator_interconnect_failure | `expert_hypothesis`, support=0 |
| `rel_accelerator_003` | `infra.compute.accelerator_memory_ecc_error` → `infra.compute.accelerator_memory_failure` | `risk` | ecc_rate_growth | sc_accelerator_interconnect_failure | `expert_hypothesis`, support=0 |
| `rel_accelerator_004` | `infra.compute.accelerator_memory_failure` → `infra.compute.accelerator_failure` | `trigger` | same_accelerator|accelerator_function_impacted | sc_accelerator_interconnect_failure | `expert_hypothesis`, support=0 |
| `rel_management_001` | `infra.management.channel_failure` → `infra.observation.visibility_loss` | `indicate` | management_plane_only | sc_management_observation_gap | `expert_hypothesis`, support=0 |
| `rel_diesel_002` | `infra.power.generator_fuel_level_abnormal` → `infra.power.ups_output_interrupt` | `risk` | fuel_below_runtime_requirement | sc_diesel_backup | `expert_hypothesis`, support=0 |
| `rel_cdu_001` | `infra.cooling.liquid_pump_failure` → `infra.cooling.liquid_loop_degrade` | `trigger` | same_liquid_loop | sc_cdu_liquid_loop | `expert_hypothesis`, support=0 |
| `rel_cdu_002` | `infra.cooling.liquid_loop_degrade` → `infra.observation.thermal_effect_pending` | `risk` | cooling_capacity_insufficient | sc_cdu_liquid_loop | `expert_hypothesis`, support=0 |
| `rel_cdu_003` | `infra.liquid.leakage` → `infra.power.device_power_loss` | `risk` | leakage_protection_failed|leakage_near_power_path | sc_cdu_liquid_loop | `expert_hypothesis`, support=0 |
| `rel_flap_route_001` | `infra.network.link_instability` → `infra.network.control_plane_session_failure` | `trigger` | same_link | sc_link_flapping_routing | `expert_hypothesis`, support=0 |
| `rel_flap_route_002` | `infra.network.control_plane_session_failure` → `infra.network.routing_protocol_failure` | `trigger` | bfd_monitoring_binding | sc_link_flapping_routing | `expert_hypothesis`, support=0 |
| `rel_flap_route_003` | `infra.network.routing_protocol_failure` → `infra.network.channel_reachability_failure` | `trigger` | route_path_affected|in_channel_path | sc_link_flapping_routing | `expert_hypothesis`, support=0 |
| `rel_congestion_001` | `infra.network.port_congestion` → `infra.network.link_quality_degrade` | `trigger` | same_port | sc_port_congestion_quality | `expert_hypothesis`, support=0 |
| `rel_congestion_002` | `infra.network.link_quality_degrade` → `infra.network.channel_quality_degrade` | `trigger` | same_channel_path|channel_quality_threshold_exceeded | sc_port_congestion_quality | `expert_hypothesis`, support=0 |
| `rel_congestion_003` | `infra.network.channel_quality_degrade` → `infra.network.channel_reachability_failure` | `risk` | loss_rate_severe | sc_port_congestion_quality | `expert_hypothesis`, support=0 |
| `rel_switch_001` | `infra.network.switching_control_failure` → `infra.network.channel_reachability_failure` | `trigger` | forwarding_path_affected|in_channel_path | sc_switching_control_reachability | `expert_hypothesis`, support=0 |
| `rel_switch_002` | `infra.network.switching_control_failure` → `infra.network.link_failure` | `risk` | member_link_blocked | sc_switching_control_reachability | `expert_hypothesis`, support=0 |
| `rel_forward_001` | `infra.network.forwarding_table_failure` → `infra.network.channel_reachability_failure` | `trigger` | in_channel_path|affected_prefix_or_destination|forwarding_loss_confirmed | sc_forwarding_table_reachability | `expert_hypothesis`, support=0 |
| `rel_forward_002` | `infra.network.control_plane_resource_pressure` → `infra.network.forwarding_table_failure` | `risk` | resource_pressure_sustained | sc_forwarding_table_reachability | `expert_hypothesis`, support=0 |
| `rel_memory_002` | `infra.compute.memory_slot_loss` → `infra.compute.memory_failure` | `indicate` | same_dimm_slot | sc_memory_ecc_to_failure | `expert_hypothesis`, support=0 |
| `rel_accelerator_health_001` | `infra.compute.accelerator_health_degrade` → `infra.compute.accelerator_interconnect_degrade` | `indicate` | same_accelerator_or_context | sc_accelerator_interconnect_failure | `expert_hypothesis`, support=0 |
| `rel_bus_001` | `infra.compute.mainboard_failure` → `infra.compute.bus_failure` | `indicate` | same_mainboard | sc_component_degradation | `expert_hypothesis`, support=0 |
| `rel_nic_001` | `infra.compute.nic_failure` → `infra.network.link_failure` | `trigger` | same_interface | sc_network_card_to_link | `expert_hypothesis`, support=0 |
| `rel_nic_slot_001` | `infra.compute.nic_slot_loss` → `infra.compute.nic_failure` | `indicate` | same_nic_slot | sc_network_card_to_link | `expert_hypothesis`, support=0 |
| `rel_fan_001` | `infra.cooling.fan_failure` → `infra.observation.thermal_effect_pending` | `risk` | cooling_redundancy_exhausted | sc_cooling_to_overheat | `expert_hypothesis`, support=0 |
| `rel_filter_001` | `infra.cooling.filter_pressure_drop_abnormal` → `infra.cooling.liquid_loop_degrade` | `trigger` | same_liquid_loop | sc_cdu_liquid_loop | `expert_hypothesis`, support=0 |
| `rel_firewall_ha_001` | `infra.network.firewall_ha_failure` → `infra.network.firewall_tunnel_failure` | `trigger` | same_firewall_ha_pair|ha_failover_failed_or_both_nodes_unavailable|tunnel_dependency | sc_firewall_ha_tunnel_failure | `expert_hypothesis`, support=0 |
| `rel_enclosure_001` | `infra.storage.enclosure_failure` → `infra.storage.io_path_abnormal` | `trigger` | same_enclosure|enclosure_member_access_loss | sc_storage_raid_io_failure | `expert_hypothesis`, support=0 |
| `rel_optical_failure_001` | `infra.network.optical_module_failure` → `infra.network.link_failure` | `trigger` | same_interface | sc_link_reachability | `expert_hypothesis`, support=0 |
| `rel_ip_conflict_channel_001` | `infra.network.ip_address_conflict` → `infra.network.channel_reachability_failure` | `trigger` | same_address_domain|in_channel_path|traffic_impact | sc_link_reachability | `expert_hypothesis`, support=0 |
| `rel_vpn_service_channel_001` | `infra.network.vpn_service_failure` → `infra.network.channel_reachability_failure` | `trigger` | vpn_dependency|in_channel_path|vpn_instance_or_tunnel_down | sc_link_reachability | `expert_hypothesis`, support=0 |
| `rel_nat_service_channel_001` | `infra.network.nat_service_failure` → `infra.network.channel_reachability_failure` | `trigger` | nat_dependency|in_channel_path|translation_failure | sc_link_reachability | `expert_hypothesis`, support=0 |
| `rel_disk_predictive_failure_001` | `infra.storage.disk_health_abnormal` → `infra.storage.disk_failure` | `risk` | predictive_failure_confirmed|failure_indicator_worsening | sc_storage_raid_io_failure | `expert_hypothesis`, support=0 |
| `rel_powergood_power_loss_001` | `infra.power.device_powergood_abnormal` → `infra.power.device_power_loss` | `indicate` | power_output_abnormal | sc_network_device_power | `expert_hypothesis`, support=0 |

## Hold 与类型缺口

这些项不是已确认故障类型，也不是已排除项；它们表示证据不足、状态待判或需要新增本体。

| 类别 | 类型/缺口 | 原因 |
|---|---|---|
| hold | `server.accelerator.npu.health_event` | pending_evidence |
| hold | `server.chassis.critical.abnormal` | pending_evidence |
| state_event_only | `server.cpu.state_event` | recovery_event_not_fault_type |
| hold | `server.external_event.unclassified` | external_rule_required |
| hold_active | `server.gpu.slot_loss` | candidate_has_unresolved_rules |
| state_event_only | `server.gpu.thermal.throttling` | protective_event_not_fault_type |
| hold | `server.gpu.xid.fault` | pending_evidence |
| hold | `server.hardware.machine_check_event` | pending_evidence |
| hold | `server.hardware.slot_loss` | pending_evidence |
| hold_active | `server.hardware_addr.fault` | vendor_semantics_pending |
| state_event_only | `server.hardware_addr.state_event` | recovery_event_not_fault_type |
| hold_active | `server.mainboard.clock.abnormal` | clock_reason_pending |
| hold_active | `server.mainboard.pcie.fault` | candidate_state_unresolved |
| state_event_only | `server.mainboard.pcie.state_event` | recovery_event_not_fault_type |
| state_event_only | `server.memory.state_event` | recovery_event_not_fault_type |
| hold_active | `server.nic.link.topology.abnormal` | topology_semantics_pending |
| state_event_only | `server.nic.state_event` | recovery_event_not_fault_type |
| hold | `server.os.critical_stop` | pending_evidence |
| hold_active | `server.power.current_probe.abnormal` | current_probe_semantics_pending |
| state_event_only | `server.psu.state_event` | recovery_event_not_fault_type |
| state_event_only | `server.storage.disk.state_event` | recovery_event_not_fault_type |
| hold_active | `server.storage.raid.pd_state.abnormal` | candidate_has_unresolved_rules |
| hold | `server.system.hw_or_power.fault` | pending_evidence |
| hold_active | `server.thermal.high` | observation_only_rules_present |
| state_event_only | `server.thermal.state_event` | recovery_event_not_fault_type |
| hold_active | `net.card.reboot` | card_reboot_reason_pending |
| state_event_only | `net.control_plane.switchover` | protective_event_not_fault_type |
| hold | `net.device.config.abnormal` | pending_evidence |
| hold | `net.device.dataplane.integrity.anomaly` | inactive_rules |
| hold | `net.device.ecc.error` | pending_evidence |
| hold | `net.device.process.abnormal` | pending_evidence |
| hold | `net.device.system.abnormal` | pending_evidence |
| hold | `net.exit.traffic.anomaly` | pending_evidence |
| hold | `net.external_event.unclassified` | external_rule_required |
| hold | `net.ib.system_event` | external_rule_required |
| hold | `net.line.traffic.anomaly` | pending_evidence |
| hold | `net.port.traffic.anomaly` | pending_evidence |
| state_event_only | `net.port.up_event` | recovery_event_not_fault_type |
| hold_active | `net.probe.nqa.fail` | probe_semantics_pending |
| hold | `net.security.attack_or_scan` | pending_evidence |
| hold | `net.syslog.level.high` | external_rule_required |
| hold | `net.traffic.burst` | pending_evidence |
| hold | `net.wdm.other.abnormal` | external_rule_required |
| hold_active | `dci.cooling.chiller.shutdown` | chiller_shutdown_reason_pending |
| hold | `dci.cooling.cooling_tower.fan.fault` | inactive_rules |
| hold | `dci.cooling.precision_ac.fan.fault` | inactive_rules |
| hold | `dci.cooling.precision_ac.filter.blocked` | inactive_rules |
| hold | `dci.cooling.water_pump.fault` | inactive_rules |
| hold_active | `dci.liquid_cooling.cdu.power_state.abnormal` | cdu_power_state_reason_pending |
| hold_active | `dci.liquid_cooling.cdu.supply_temperature.abnormal` | threshold_semantics_pending |
| state_event_only | `dci.power.diesel.start` | protective_event_not_fault_type |
| state_event_only | `dci.power.ups.battery_discharge` | protective_event_not_fault_type |
| hold_active | `dci.power.ups.battery_switch.open` | battery_switch_state_pending |
| hold_active | `dci.power.ups.supply_mode.abnormal` | ups_supply_mode_pending |
| hold_active | `dci.rack_pdu.zero_current` | rack_zero_current_reason_pending |
| gap | `infra.compute.node_unavailable` | 现有 L2 缺少计算节点整体不可用结果本体，不能用网络可达性或任务影响凑链。 |
| gap | `infra.compute.node_boot_abnormal` | CMOS、PowerGood 和主板供电自检需要一个明确的启动过程终点，不能直接推成节点不可用。 |
| gap | `infra.network.multicast_service_unavailable` | 组播转发面与单播通道可达性不同本体；若需表达业务影响，应独立建终点。 |
| gap | `infra.storage.raid_array_state_abnormal` | 现有存储类型缺少盘故障与 I/O 路径异常之间的阵列状态本体，不能用物理盘故障直接代替整个阵列状态。 |

## 规则级溯源

完整规则级视图见 [l2_alert_lineage.csv](../generated/review/l2_alert_lineage.csv)。当前结论摘要见 [conclusions](../../conclusions/README.md)。
链路为 `record_uid/source_rule_id → candidate_fault_type → L2 type → scenario → relation → condition`；`relation_conditions` 按 `relation_id:condition_id,condition_id` 保留边与条件的对应关系。

