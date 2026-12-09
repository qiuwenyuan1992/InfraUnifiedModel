#!/usr/bin/env python3
"""从候选故障类型导出 L2 故障类型草案。"""

import csv
from collections import Counter, defaultdict
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]
REVIEW_DIR = MODULE / "generated/review"

# candidate_fault_type -> (L2 type, L2 name)
# 只映射对象和机理已经明确的 active candidate。
# pending/blocked/inactive、恢复/保护事件、原因待判入口不进入 L2 类型。
L2_MAPPINGS = {
    # server
    "server.accelerator.npu.health.degrade": ("infra.compute.accelerator_health_degrade", "加速器健康劣化"),
    "server.cpu.fault": ("infra.compute.cpu_failure", "CPU 故障"),
    "server.fan.fault": ("infra.cooling.fan_failure", "风扇故障"),
    "server.gpu.hw.fault": ("infra.compute.accelerator_failure", "加速器硬件故障"),
    "server.gpu.interconnect.link.fail": ("infra.compute.accelerator_interconnect_failure", "加速器互连故障"),
    "server.gpu.memory.ce.high": ("infra.compute.accelerator_memory_ecc_error", "加速器显存 ECC 错误"),
    "server.gpu.memory.hw_error": ("infra.compute.accelerator_memory_failure", "加速器显存故障"),
    "server.gpu.memory.ue": ("infra.compute.accelerator_memory_ecc_error", "加速器显存 ECC 错误"),
    "server.gpu.nvlink.optical.power.abnormal": ("infra.compute.accelerator_interconnect_degrade", "加速器互连劣化"),
    "server.liquid.leakage": ("infra.liquid.leakage", "液体泄漏"),
    "server.mainboard.bus.fault": ("infra.compute.bus_failure", "系统总线故障"),
    "server.mainboard.fault": ("infra.compute.mainboard_failure", "主板故障"),
    "server.mainboard.pcie.fault": ("infra.compute.pcie_interconnect_abnormal", "PCIe 互连异常"),
    "server.mainboard_cmos.fault": ("infra.compute.cmos_failure", "CMOS 故障"),
    "server.memory.capacity.high": ("infra.compute.memory_capacity_pressure", "内存容量压力"),
    "server.memory.ce.high": ("infra.compute.memory_ecc_error", "内存 ECC 错误"),
    "server.memory.hw.fault": ("infra.compute.memory_failure", "内存故障"),
    "server.memory.slot_loss": ("infra.compute.memory_slot_loss", "内存掉件"),
    "server.memory.ue": ("infra.compute.memory_ecc_error", "内存 ECC 错误"),
    "server.nic.hw_or_link.fault": ("infra.compute.nic_failure", "网卡故障"),
    "server.nic.link.crc_error": ("infra.network.link_quality_degrade", "链路质量劣化"),
    "server.nic.link.down": ("infra.network.link_failure", "链路中断"),
    "server.nic.link.signal_quality.abnormal": ("infra.network.link_quality_degrade", "链路质量劣化"),
    "server.nic.optical_module.fail": ("infra.network.optical_module_failure", "光模块故障"),
    "server.nic.optical_module.voltage.abnormal": ("infra.network.optical_module_health_degrade", "光模块健康劣化"),
    "server.nic.slot_loss": ("infra.compute.nic_slot_loss", "网卡掉件"),
    "server.power.voltage.abnormal": ("infra.power.device_rail_abnormal", "设备供电轨异常"),
    "server.psu.fault": ("infra.power.device_module_failure", "设备电源模块故障"),
    "server.psu.powergood.abnormal": ("infra.power.device_powergood_abnormal", "设备 PowerGood 信号异常"),
    "server.psu.predictive_failure": ("infra.power.device_module_health_abnormal", "设备电源模块健康异常"),
    "server.psu.slot_loss": ("infra.power.device_module_slot_loss", "设备电源模块掉件"),
    "server.psu.warning": ("infra.power.device_module_degrade", "设备电源模块劣化"),
    "server.redundancy.lost": ("infra.power.redundancy_loss", "供电冗余丢失"),
    "server.storage.disk.capacity.low": ("infra.storage.disk_capacity_pressure", "磁盘容量压力"),
    "server.storage.disk.health.anomaly": ("infra.storage.disk_degrade", "物理盘劣化"),
    "server.storage.disk.hw.fault": ("infra.storage.disk_failure", "物理盘故障"),
    "server.storage.disk.io_error": ("infra.storage.io_path_abnormal", "存储 I/O 路径异常"),
    "server.storage.disk.lifetime.high": ("infra.storage.disk_degrade", "物理盘劣化"),
    "server.storage.disk.media_or_write.anomaly": ("infra.storage.disk_degrade", "物理盘劣化"),
    "server.storage.disk.predictive_failure": ("infra.storage.disk_health_abnormal", "物理盘健康异常"),
    "server.storage.disk.slot_loss": ("infra.storage.disk_slot_loss", "物理盘掉件"),
    "server.storage.disk.smart.anomaly": ("infra.storage.disk_degrade", "物理盘劣化"),
    "server.storage.enclosure.fault": ("infra.storage.enclosure_failure", "存储扩展柜故障"),
    "server.storage.raid.bbu.abnormal": ("infra.storage.raid_battery_failure", "RAID 电池故障"),
    "server.storage.raid.controller.fault": ("infra.storage.raid_controller_failure", "RAID 控制器故障"),
    "server.system.power_loss": ("infra.power.device_power_loss", "设备掉电"),

    # network
    "net.acl.resource.exhausted": ("infra.network.policy_resource_pressure", "策略资源压力"),
    "net.card.fault": ("infra.network.card_failure", "网络板卡故障"),
    "net.device.clock.abnormal": ("infra.network.clock_failure", "网络设备时钟故障"),
    "net.device.cpu.high": ("infra.network.control_plane_resource_pressure", "控制面资源压力"),
    "net.device.fan.fault": ("infra.cooling.fan_failure", "风扇故障"),
    "net.device.memory.high": ("infra.network.control_plane_resource_pressure", "控制面资源压力"),
    "net.device.psu.fault": ("infra.power.device_module_failure", "设备电源模块故障"),
    "net.device.temperature.high": ("infra.thermal.component_overheat", "部件温度异常"),
    "net.firewall.ha.state.abnormal": ("infra.network.firewall_ha_failure", "防火墙 HA 故障"),
    "net.firewall.session.create_rate.high": ("infra.network.firewall_session_pressure", "防火墙会话压力"),
    "net.firewall.session.total.high": ("infra.network.firewall_session_pressure", "防火墙会话压力"),
    "net.firewall.tunnel.abnormal": ("infra.network.firewall_tunnel_failure", "防火墙隧道故障"),
    "net.ip.conflict": ("infra.network.ip_address_conflict", "IP 地址冲突"),
    "net.line.latency.high": ("infra.network.channel_quality_degrade", "通道传输质量劣化"),
    "net.line.packet_loss.high": ("infra.network.channel_quality_degrade", "通道传输质量劣化"),
    "net.line.reachability.fail": ("infra.network.channel_reachability_failure", "通道可达性故障"),
    "net.link.bit_error_rate.high": ("infra.network.link_quality_degrade", "链路质量劣化"),
    "net.mac_table.abnormal": ("infra.network.forwarding_table_failure", "转发表故障"),
    "net.management.snmp.abnormal": ("infra.management.channel_failure", "管理通道故障"),
    "net.multicast.abnormal": ("infra.network.multicast_service_failure", "组播服务故障"),
    "net.nat.service.abnormal": ("infra.network.nat_service_failure", "NAT 服务故障"),
    "net.optical.performance.abnormal": ("infra.network.optical_module_health_degrade", "光模块健康劣化"),
    "net.port.crc_error": ("infra.network.link_quality_degrade", "链路质量劣化"),
    "net.port.down": ("infra.network.link_failure", "链路中断"),
    "net.port.drop.high": ("infra.network.link_quality_degrade", "链路质量劣化"),
    "net.port.flapping": ("infra.network.link_instability", "链路震荡"),
    "net.port.queue_drop.high": ("infra.network.port_congestion", "端口拥塞"),
    "net.protocol.bfd.down": ("infra.network.control_plane_session_failure", "控制面会话故障"),
    "net.protocol.bgp.peer.abnormal": ("infra.network.routing_protocol_failure", "路由协议故障"),
    "net.protocol.isis.neighbor.abnormal": ("infra.network.routing_protocol_failure", "路由协议故障"),
    "net.protocol.ospf.neighbor.abnormal": ("infra.network.routing_protocol_failure", "路由协议故障"),
    "net.protocol.m_lag.abnormal": ("infra.network.switching_control_failure", "二层与冗余控制故障"),
    "net.protocol.stp.abnormal": ("infra.network.switching_control_failure", "二层与冗余控制故障"),
    "net.qos.drop.high": ("infra.network.port_congestion", "端口拥塞"),
    "net.reachability.probe.fail": ("infra.network.node_reachability_failure", "节点可达性故障"),
    "net.routing.table.abnormal": ("infra.network.forwarding_table_failure", "转发表故障"),
    "net.stack.abnormal": ("infra.network.switching_control_failure", "二层与冗余控制故障"),
    "net.vpn.state.abnormal": ("infra.network.vpn_service_failure", "VPN 服务故障"),
    "net.vpn.traffic.high": ("infra.network.vpn_capacity_pressure", "VPN 容量压力"),
    "net.wdm.hardware.fault": ("infra.network.wdm_hardware_failure", "波分硬件故障"),
    "net.wdm.line.fault": ("infra.network.wdm_line_failure", "波分线路故障"),
    "net.wdm.port.fault": ("infra.network.wdm_port_failure", "波分端口故障"),
    "net.wdm.protection_switch.abnormal": ("infra.network.wdm_protection_abnormal", "波分保护异常"),
    "net.wdm.service.abnormal": ("infra.network.wdm_service_failure", "波分业务故障"),

    # DCI
    "dci.cooling.chiller.fault": ("infra.cooling.chiller_failure", "冷机故障"),
    "dci.cooling.chiller.load.high": ("infra.cooling.chiller_capacity_pressure", "冷机容量压力"),
    "dci.cooling.cold_aisle.humidity.abnormal": ("infra.cooling.environment_abnormal", "机房环境异常"),
    "dci.cooling.cold_aisle.temperature.abnormal": ("infra.cooling.environment_abnormal", "机房环境异常"),
    "dci.liquid_cooling.cdu.communication.abnormal": ("infra.management.channel_failure", "管理通道故障"),
    "dci.liquid_cooling.cdu.filter.pressure_drop.abnormal": ("infra.cooling.filter_pressure_drop_abnormal", "液冷过滤器压差异常"),
    "dci.liquid_cooling.cdu.leakage": ("infra.liquid.leakage", "液体泄漏"),
    "dci.liquid_cooling.cdu.power.abnormal": ("infra.power.device_power_loss", "设备掉电"),
    "dci.liquid_cooling.cdu.pump.fault": ("infra.cooling.liquid_pump_failure", "液冷循环泵故障"),
    "dci.power.diesel_fuel_level.abnormal": ("infra.power.generator_fuel_level_abnormal", "柴发燃油液位异常"),
    "dci.power.mains_input.supply_interrupt": ("infra.power.facility_supply_interrupt", "机房供电源中断"),
    "dci.power.mains_input.voltage_abnormal": ("infra.power.facility_supply_degrade", "机房供电源劣化"),
    "dci.power.rack_current.overload": ("infra.power.rack_capacity_pressure", "机柜供电容量压力"),
    "dci.power.transformer.supply_interrupt": ("infra.power.facility_supply_interrupt", "机房供电源中断"),
    "dci.power.ups.battery_cell_temperature.abnormal": ("infra.power.battery_degrade", "UPS 电池劣化"),
    "dci.power.ups.battery_soc.low": ("infra.power.battery_capacity_pressure", "UPS 电池容量压力"),
    "dci.power.ups.battery_voltage.abnormal": ("infra.power.battery_degrade", "UPS 电池劣化"),
    "dci.power.ups.input_interrupt": ("infra.power.ups_input_interrupt", "UPS 输入中断"),
    "dci.power.ups.output_frequency.abnormal": ("infra.power.ups_output_quality_degrade", "UPS 输出质量劣化"),
    "dci.power.ups.output_interrupt": ("infra.power.ups_output_interrupt", "UPS 输出中断"),
    "dci.rack_pdu.dual_power_loss": ("infra.power.rack_power_loss", "机柜双路掉电"),
    "dci.rack_pdu.single_power_loss": ("infra.power.rack_power_redundancy_loss", "机柜单路掉电"),
}

# active 但暂不建 L2 的 candidate，说明原因。
ACTIVE_HOLDS = {
    "server.mainboard.clock.abnormal": "clock_reason_pending",
    "server.gpu.slot_loss": "candidate_has_unresolved_rules",
    "server.hardware_addr.fault": "vendor_semantics_pending",
    "server.nic.link.topology.abnormal": "topology_semantics_pending",
    "server.power.current_probe.abnormal": "current_probe_semantics_pending",
    "net.card.reboot": "card_reboot_reason_pending",
    "net.probe.nqa.fail": "probe_semantics_pending",
    "dci.cooling.chiller.shutdown": "chiller_shutdown_reason_pending",
    "dci.liquid_cooling.cdu.power_state.abnormal": "cdu_power_state_reason_pending",
    "dci.liquid_cooling.cdu.supply_temperature.abnormal": "threshold_semantics_pending",
    "dci.power.ups.battery_switch.open": "battery_switch_state_pending",
    "dci.power.ups.supply_mode.abnormal": "ups_supply_mode_pending",
    "dci.rack_pdu.zero_current": "rack_zero_current_reason_pending",
    "server.storage.raid.pd_state.abnormal": "candidate_has_unresolved_rules",
    "server.thermal.high": "observation_only_rules_present",
}

STATE_EVENT_TYPES = {"recovery", "protective"}

# 尚无独立告警入口、但传播知识需要的类型缺口。evidence_basis 仍为 draft；
# 等候选规则或真实证据接入后再补充 candidate 来源。
EXTRA_L2_TYPES = [
    ("infra.cooling.liquid_loop_degrade", "液冷回路劣化"),
]

# 同一个 candidate 不能既映射又暂缓，否则先查 mappings 会静默吞掉 hold。
assert not (set(L2_MAPPINGS) & set(ACTIVE_HOLDS)), (
    f"candidate 同时出现在 L2_MAPPINGS 和 ACTIVE_HOLDS: {sorted(set(L2_MAPPINGS) & set(ACTIVE_HOLDS))}"
)


def load_candidates():
    candidates = []
    family_by_candidate = {}
    for domain in ("server", "network", "dci"):
        summary_rows = list(
            csv.DictReader((REVIEW_DIR / f"{domain}_type_summary.csv").open(encoding="utf-8"))
        )
        family_rows = list(
            csv.DictReader((REVIEW_DIR / f"{domain}_type_families.csv").open(encoding="utf-8"))
        )
        for family in family_rows:
            for candidate in family["candidate_types"].split("|"):
                if candidate:
                    family_by_candidate[candidate] = family
        candidates.extend(summary_rows)
    return candidates, family_by_candidate


def candidate_decision(candidate, family):
    fault_state = candidate["fault_state"]
    review_status = family["review_status"]
    candidate_type = candidate["candidate_fault_type"]

    if candidate_type in L2_MAPPINGS:
        if review_status != "active":
            raise SystemExit(f"非 active candidate 不应映射 L2: {candidate_type}")
        if fault_state in STATE_EVENT_TYPES:
            return ("state_event_only", "", "", f"{fault_state}_event_not_fault_type")
        if not fault_state or fault_state == "null":
            return ("hold_active", "", "", "candidate_state_unresolved")
        return ("map_to_l2", *L2_MAPPINGS[candidate_type], "")
    if candidate_type in ACTIVE_HOLDS:
        return "hold_active", "", "", ACTIVE_HOLDS[candidate_type]
    if review_status in {"pending", "blocked", "inactive"}:
        reason = {
            "pending": "pending_evidence",
            "blocked": "external_rule_required",
            "inactive": "inactive_rules",
        }[review_status]
        return "hold", "", "", reason
    if fault_state in STATE_EVENT_TYPES:
        return "state_event_only", "", "", f"{fault_state}_event_not_fault_type"
    raise SystemExit(f"active candidate 未处理: {candidate_type}")


def main():
    candidates, family_by_candidate = load_candidates()
    mapping_rows = []
    grouped = defaultdict(list)

    for candidate in candidates:
        candidate_type = candidate["candidate_fault_type"]
        family = family_by_candidate[candidate_type]
        decision, l2_type, l2_name, reason = candidate_decision(candidate, family)
        mapping_rows.append(
            {
                "domain": candidate["domain"],
                "candidate_fault_type": candidate_type,
                "family_type": family["family_type"],
                "family_review_status": family["review_status"],
                "candidate_fault_state": candidate["fault_state"],
                "rule_count": int(candidate["rule_count"]),
                "enabled_count": int(candidate["enabled_count"]),
                "l2_decision": decision,
                "l2_type": l2_type,
                "l2_name": l2_name,
                "hold_reason": reason,
                "status": "draft" if l2_type else "",
            }
        )
        if l2_type:
            grouped[l2_type].append((candidate, l2_name, family))

    mapping_fields = [
        "domain", "candidate_fault_type", "family_type", "family_review_status",
        "candidate_fault_state", "rule_count", "enabled_count", "l2_decision",
        "l2_type", "l2_name", "hold_reason", "status",
    ]
    mapping_path = REVIEW_DIR / "l2_candidate_mapping_draft.csv"
    with mapping_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=mapping_fields)
        writer.writeheader()
        writer.writerows(mapping_rows)

    type_rows = []
    for l2_type, members in sorted(grouped.items()):
        candidates_for_type = [member[0] for member in members]
        states = Counter(
            row["fault_state"] or "unresolved" for row in candidates_for_type
        )
        type_rows.append(
            {
                "l2_type": l2_type,
                "l2_name": members[0][1],
                "status": "draft",
                "evidence_basis": "alert_rules_only",
                "incident_support_count": 0,
                "candidate_count": len(members),
                "rule_count": sum(int(row["rule_count"]) for row in candidates_for_type),
                "enabled_count": sum(int(row["enabled_count"]) for row in candidates_for_type),
                "domains": "|".join(sorted({row["domain"] for row in candidates_for_type})),
                "candidate_types": "|".join(row["candidate_fault_type"] for row in candidates_for_type),
                "candidate_fault_state_distribution": "|".join(
                    f"{state}:{count}" for state, count in sorted(states.items())
                ),
            }
        )

    for l2_type, l2_name in EXTRA_L2_TYPES:
        type_rows.append(
            {
                "l2_type": l2_type,
                "l2_name": l2_name,
                "status": "draft",
                "evidence_basis": "expert_hypothesis",
                "incident_support_count": 0,
                "candidate_count": 0,
                "rule_count": 0,
                "enabled_count": 0,
                "domains": "",
                "candidate_types": "",
                "candidate_fault_state_distribution": "",
            }
        )

    type_fields = [
        "l2_type", "l2_name", "status", "evidence_basis", "incident_support_count",
        "candidate_count", "rule_count", "enabled_count", "domains",
        "candidate_types", "candidate_fault_state_distribution",
    ]
    type_path = REVIEW_DIR / "l2_type_draft.csv"
    with type_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=type_fields)
        writer.writeheader()
        writer.writerows(type_rows)

    decision_counts = Counter(row["l2_decision"] for row in mapping_rows)
    print(f"candidate mapping {len(mapping_rows)} rows -> {mapping_path}")
    print(f"L2 draft types {len(type_rows)} rows -> {type_path}")
    print("decisions", dict(decision_counts))


if __name__ == "__main__":
    main()
