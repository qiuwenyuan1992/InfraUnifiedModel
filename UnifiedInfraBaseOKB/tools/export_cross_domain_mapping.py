#!/usr/bin/env python3
"""导出三域候选类型的跨域归并清单。"""

import csv
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]

MAPPINGS = {
    "reachability": {
        "unified_type": "infra.reachability",
        "unified_name": "可达性与中断层级",
        "server_types": "server.nic.link.down",
        "network_types": "net.port.down|net.line.reachability.fail|net.reachability.probe.fail",
        "dci_types": "",
        "relation": "same_fault_hierarchy",
        "merge_rule": "按可达性层级区分：server 网卡链路和 network 端口为链路层，专线为通道层，设备探活为节点层。链路层中断可作为通道层或节点层失败的原因，但不能把不同层级合并为同一 observation。",
    },
    "link.quality": {
        "unified_type": "infra.network.link_quality_degrade|infra.network.channel_quality_degrade",
        "unified_name": "链路/通道质量劣化层级",
        "server_types": "server.nic.link.crc_error|server.nic.link.signal_quality.abnormal",
        "network_types": "net.port.crc_error|net.port.drop.high|net.link.bit_error_rate.high|net.line.packet_loss.high|net.line.latency.high",
        "dci_types": "",
        "relation": "same_fault_hierarchy",
        "merge_rule": "端口/网卡 CRC、误码、丢包、信号质量归链路层质量；金融专线端到端丢包/延迟归通道层质量。两层允许因果关联，不合并为同一 observation。",
    },
    "optical_module": {
        "unified_type": "infra.network.optical_module_failure|infra.network.optical_module_health_degrade",
        "unified_name": "光模块故障与健康劣化",
        "server_types": "server.nic.optical_module.fail",
        "network_types": "net.optical.performance.abnormal",
        "dci_types": "",
        "relation": "same_fault_body_different_state_annotation",
        "merge_rule": "failure 与 health_degrade 是两个 L2 type；mapping 层保留同本体不同状态标注，不共用 unified_type。",
    },
    "power.supply": {
        "unified_type": "infra.power.supply_chain",
        "unified_name": "供电链路异常",
        "server_types": "server.psu.fault|server.system.power_loss|server.power.voltage.abnormal|server.psu.powergood.abnormal",
        "network_types": "net.device.psu.fault",
        "dci_types": "dci.power.mains_input.voltage_abnormal|dci.power.mains_input.supply_interrupt|dci.power.transformer.supply_interrupt|dci.power.ups.input_interrupt|dci.power.ups.output_interrupt|dci.power.ups.supply_mode.abnormal|dci.power.ups.output_frequency.abnormal",
        "relation": "same_fault_hierarchy",
        "merge_rule": "按供电路径层级区分：DCI 市电/变压器/UPS 是机房供电路径，server/network PSU 是设备内电源部件。允许因果关联，不能直接合并为同一故障本体。",
    },
    "power.redundancy": {
        "unified_type": "infra.power.redundancy_or_capacity",
        "unified_name": "供电冗余与容量",
        "server_types": "server.redundancy.lost|server.psu.warning",
        "network_types": "",
        "dci_types": "dci.power.rack_current.overload|dci.power.ups.battery_soc.low|dci.power.diesel_fuel_level.abnormal",
        "relation": "same_fault_body_different_state",
        "merge_rule": "共享供电冗余/容量审核对象，但状态由明细证据决定：冗余能力已失效可为 fault，预警、过载、SOC 不足和油箱液位可为 risk，不用统一类型覆盖状态。",
    },
    "thermal.component": {
        "unified_type": "infra.component.thermal.abnormal",
        "unified_name": "部件内部温度异常",
        "server_types": "server.thermal.high|server.gpu.thermal.throttling",
        "network_types": "net.device.temperature.high",
        "dci_types": "",
        "relation": "same_fault_hierarchy",
        "merge_rule": "UPS 电池单体温度归 UPS 电池健康组，与 battery_degrade 对齐；network 设备温度单独映射 component_overheat。电池温度是电池健康 discriminator，不再与通用部件温度共用 unified_type。",
    },
    "thermal.environment": {
        "unified_type": "infra.cooling.environment_risk",
        "unified_name": "机房环境与制冷能力风险",
        "server_types": "",
        "network_types": "",
        "dci_types": "dci.cooling.cold_aisle.temperature.abnormal|dci.cooling.cold_aisle.humidity.abnormal|dci.cooling.chiller.load.high",
        "relation": "same_risk_body",
        "merge_rule": "冷通道温湿度和冷机高负载按环境与制冷能力风险审核；供液温度不并入本组，待阈值与设计范围证据单独判定。",
    },
    "liquid_cooling.supply_temperature": {
        "unified_type": "infra.cooling.supply_temperature.pending",
        "unified_name": "供液温度待判定",
        "server_types": "",
        "network_types": "",
        "dci_types": "dci.liquid_cooling.cdu.supply_temperature.abnormal",
        "relation": "pending_external_rules",
        "merge_rule": "供液温度异常当前按冷却服务质量劣化保留 degrade，并带 threshold_semantics_pending；阈值未核对前不并入环境风险，也不得改写明细状态。",
    },
    "liquid.leakage": {
        "unified_type": "infra.liquid.leakage",
        "unified_name": "液体泄漏",
        "server_types": "server.liquid.leakage",
        "network_types": "",
        "dci_types": "dci.liquid_cooling.cdu.leakage",
        "relation": "same_fault_body",
        "merge_rule": "服务器漏液与 CDU 漏液按漏液测点/管路对象区分实例，本体同为液体泄漏。",
    },
    "fan.fault": {
        "unified_type": "infra.fan.fault",
        "unified_name": "风扇故障",
        "server_types": "server.fan.fault",
        "network_types": "net.device.fan.fault",
        "dci_types": "dci.cooling.cooling_tower.fan.fault|dci.cooling.precision_ac.fan.fault",
        "relation": "same_fault_body",
        "merge_rule": "按风扇所属对象区分服务器风扇、网络设备风扇、冷却塔风机和精密空调风机。",
    },
    "compute_resource": {
        "unified_type": "infra.compute_resource.risk",
        "unified_name": "计算资源容量风险",
        "server_types": "server.memory.capacity.high",
        "network_types": "net.device.cpu.high|net.device.memory.high",
        "dci_types": "",
        "relation": "same_risk_body",
        "merge_rule": "按设备对象和资源类型区分；容量风险不默认等同硬件故障。",
    },
    "memory_ecc": {
        "unified_type": "infra.compute.memory_ecc_error|infra.compute.memory_failure",
        "unified_name": "内存 ECC 与非 ECC 硬件故障",
        "server_types": "server.memory.ce.high|server.memory.ue|server.memory.hw.fault",
        "network_types": "",
        "dci_types": "",
        "relation": "same_fault_body_different_state_annotation",
        "merge_rule": "CE 与 UE 同属 ECC 错误，fault_state 区分 degrade/fault；非 ECC 机制的内存硬件故障独立为 memory_failure。",
    },
    "memory_ecc.network_pending": {
        "unified_type": "infra.memory.ecc_error.pending",
        "unified_name": "网络设备 ECC 待判定",
        "server_types": "",
        "network_types": "net.device.ecc.error",
        "dci_types": "",
        "relation": "pending_external_rules",
        "merge_rule": "网络设备 ECC 当前为空状态 + ecc_type_unknown，待确认 CE/UE、内存本体和 fault_part 后再决定是否与服务器内存 ECC 共享本体。",
    },
    "external_event": {
        "unified_type": "infra.external_event.unclassified",
        "unified_name": "跨域或未归类外部事件",
        "server_types": "server.external_event.unclassified",
        "network_types": "net.external_event.unclassified|net.syslog.level.high|net.ib.system_event|net.device.system.abnormal",
        "dci_types": "",
        "relation": "pending_external_rules",
        "merge_rule": "本体跨域或依赖外部规则的入口先留在来源域 external_event，subtype 记录真实本体或入口；解析后按本体迁入目标域。",
    },
}


def main():
    review_dir = MODULE / "generated/review"
    output_path = review_dir / "cross_domain_type_mapping.csv"
    fields = [
        "mapping_key", "unified_type", "unified_name", "server_types",
        "network_types", "dci_types", "relation", "merge_rule",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for mapping_key, mapping in MAPPINGS.items():
            writer.writerow({"mapping_key": mapping_key, **mapping})
    print(f"跨域类型归并清单 {len(MAPPINGS)} 组写入 {output_path}")


if __name__ == "__main__":
    main()
