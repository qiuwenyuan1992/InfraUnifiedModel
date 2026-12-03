#!/usr/bin/env python3
"""生成网络域第一轮人工审核类型族。"""

import csv
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1]


FAMILIES = {
    "net.port.traffic.anomaly": {
        "types": [
            "net.port.traffic.anomaly", "net.port.queue_drop.high", "net.qos.drop.high",
            "net.traffic.burst",
        ],
        "name": "端口流量与拥塞异常",
        "description": "端口对象出现流量超限、掉零、突降、突增、微突发、队列丢包或 QoS 丢包，属于承载状态症状。",
        "discriminator": "以端口为对象；核对方向、队列、阈值与基线。高、掉零、突增、突降、微突发、队列丢包均为观测判别，不作为故障本体合并依据。",
        "confidence": "medium",
    },
    "net.device.reachability.fail": {
        "types": ["net.reachability.probe.fail"],
        "name": "设备探活失败",
        "description": "带内或带外探活失败，目标设备可达性异常。",
        "discriminator": "以设备为对象；需区分带内/带外、探测目标、替代路径和管理通道。",
        "confidence": "high",
    },
    "net.line.reachability.fail": {
        "types": ["net.line.reachability.fail"],
        "name": "专线中断",
        "description": "专线探活或业务通道中断，承载业务不可达。",
        "discriminator": "以专线为对象；需核对专线两端、路由、承载业务和对端状态。与设备探活失败不合并。",
        "confidence": "high",
    },
    "net.port.link_quality": {
        "types": ["net.port.crc_error", "net.port.drop.high", "net.link.bit_error_rate.high"],
        "name": "端口链路质量劣化",
        "description": "端口链路出现 CRC、丢包或误码率异常，指向物理链路质量劣化。",
        "discriminator": "以端口链路为对象；需核对 CRC、误码率、丢包方向、对端端口、光/电缆和链路质量趋势。",
        "confidence": "high",
    },
    "net.device.hardware.fault": {
        "types": [
            "net.card.fault", "net.card.reboot",
            "net.device.fan.fault", "net.device.psu.fault", "net.device.temperature.high",
            "net.device.ecc.error",
        ],
        "name": "网络设备硬件故障",
        "description": "网络设备板卡、电源、风扇、温度或内存等部件出现故障。",
        "discriminator": "以设备部件为对象；需核对部件在位状态、硬件告警、温度/电源指标和冗余状态。",
        "confidence": "medium",
    },
    "net.device.compute_resource.high": {
        "types": ["net.device.cpu.high", "net.device.memory.high"],
        "name": "网络设备计算资源过高",
        "description": "设备 CPU 或内存使用率过高，可能影响控制面处理。",
        "discriminator": "以设备计算资源为对象；需核对 CPU/内存、进程占用、协议报文速率和管理面响应。",
        "confidence": "high",
    },
    "net.device.resource_capacity.high": {
        "types": ["net.firewall.session.create_rate.high", "net.firewall.session.total.high"],
        "name": "网络设备资源容量异常",
        "description": "防火墙会话表或新建会话速率等容量型资源异常。",
        "discriminator": "以资源容量为对象；需核对资源类型、占用、上限、增长速率和限制策略。",
        "confidence": "medium",
    },
    "net.device.dataplane.integrity.anomaly": {
        "types": ["net.device.dataplane.integrity.anomaly"],
        "name": "设备数据面完整性异常",
        "description": "设备数据面收发包守恒异常，可能存在转发丢包或收发不对称。",
        "discriminator": "以设备数据面为对象；需核对设备、端口、收发包数和业务路径。",
        "confidence": "medium",
    },
    "net.optical_layer.degrade": {
        "types": ["net.optical.performance.abnormal"],
        "name": "光模块性能劣化",
        "description": "光模块光功率、温度或偏置电流等 DOM 性能指标劣化。",
        "discriminator": "以光模块为对象；需核对 DOM 指标、光功率趋势、温度和端口状态。",
        "confidence": "medium",
    },
    "net.wdm.fault": {
        "types": [
            "net.wdm.hardware.fault", "net.wdm.line.fault", "net.wdm.port.fault",
            "net.wdm.protection_switch.abnormal", "net.wdm.service.abnormal",
            "net.wdm.other.abnormal",
        ],
        "name": "波分系统故障",
        "description": "波分硬件、线路、端口、保护倒换、业务通道或其他波分告警。",
        "discriminator": "以波分部件或通道为对象；需核对 OTN 告警、保护状态、通道状态和对应光层指标。",
        "confidence": "medium",
    },
    "net.routing_protocol.abnormal": {
        "types": [
            "net.protocol.bgp.peer.abnormal", "net.protocol.bfd.down",
            "net.protocol.ospf.neighbor.abnormal", "net.protocol.isis.neighbor.abnormal",
        ],
        "name": "路由与交换协议异常",
        "description": "BGP、OSPF、ISIS、BFD 等路由协议，或 STP、M-LAG、堆叠等二层/交换控制协议状态异常。",
        "discriminator": "以协议会话或交换控制状态为对象；需核对邻居/会话状态、Hello/BFD 记录、拓扑变化、成员链路和关联端口。",
        "confidence": "medium",
    },
    "net.switching_control.abnormal": {
        "types": ["net.protocol.stp.abnormal", "net.protocol.m_lag.abnormal", "net.stack.abnormal", "net.control_plane.switchover"],
        "name": "二层与冗余控制异常",
        "description": "STP、M-LAG、堆叠等二层/交换控制状态异常，或主控板主备切换等冗余控制事件。",
        "discriminator": "以交换/冗余控制状态为对象；需核对成员链路、环路防护、双活状态和主备切换原因。主备切换可为事件，根因待判。",
        "confidence": "medium",
    },
    "net.forwarding_table.abnormal": {
        "types": ["net.routing.table.abnormal", "net.mac_table.abnormal"],
        "name": "转发表异常",
        "description": "路由表或 MAC 地址表等转发表项异常，可能导致转发路径错误或表项丢失。",
        "discriminator": "以转发表为对象；需核对表项数量、来源协议、缺失路由/ MAC、拓扑变化和硬件表项占用。",
        "confidence": "medium",
    },
    "net.service_function.abnormal": {
        "types": [
            "net.nat.service.abnormal", "net.firewall.ha.state.abnormal",
            "net.firewall.tunnel.abnormal", "net.vpn.state.abnormal",
            "net.vpn.traffic.high", "net.multicast.abnormal",
        ],
        "name": "网络服务功能异常",
        "description": "NAT、VPN、防火墙 HA/隧道/会话、组播或地址冲突等服务功能异常。",
        "discriminator": "以服务功能为对象；需核对服务状态、会话表、实例、策略和承载业务。",
        "confidence": "medium",
    },
    "net.security.event": {
        "types": ["net.security.attack_or_scan"],
        "name": "网络安全事件",
        "description": "设备检测到攻击、扫描等安全行为。",
        "discriminator": "以安全事件为对象；需核对来源、目的、速率、设备类型和攻击类型。",
        "confidence": "low",
    },
    "net.line.quality.abnormal": {
        "types": ["net.line.packet_loss.high", "net.line.latency.high"],
        "name": "专线质量异常",
        "description": "专线丢包或延迟异常，反映专线传输质量劣化。",
        "discriminator": "以专线为对象；需核对丢包率、延迟、探测路径和两端状态。",
        "confidence": "medium",
    },
    "net.device.software_or_config.abnormal": {
        "types": ["net.device.process.abnormal", "net.device.config.abnormal", "net.device.system.abnormal", "net.ip.conflict"],
        "name": "网络设备软件或配置异常",
        "description": "设备进程、配置、系统状态或地址分配配置异常。",
        "discriminator": "以软件/配置为对象；需核对进程、配置变更、系统日志、版本状态和地址分配。语义过泛的类型须结合外部规则细分。",
        "confidence": "low",
    },
    "net.management.channel.abnormal": {
        "types": ["net.management.snmp.abnormal"],
        "name": "网络管理通道异常",
        "description": "SNMP 等网络管理通道或服务异常。",
        "discriminator": "以管理通道为对象；需核对管理服务、采集连通性和管理面权限。",
        "confidence": "low",
    },
    "net.device.clock.abnormal": {
        "types": ["net.device.clock.abnormal"],
        "name": "网络设备时钟异常",
        "description": "设备系统时钟或时钟源异常。",
        "discriminator": "以设备时钟为对象；需核对 NTP/时钟源状态和时钟偏差。",
        "confidence": "low",
    },
    "net.acl.resource.exhausted": {
        "types": ["net.acl.resource.exhausted"],
        "name": "ACL 资源耗尽",
        "description": "设备 ACL 表项或策略资源达到容量上限。",
        "discriminator": "以 ACL 资源为对象；需核对表项占用、策略下发失败记录和设备容量。",
        "confidence": "low",
    },
    "net.probe.nqa.fail": {
        "types": ["net.probe.nqa.fail"],
        "name": "NQA 探测失败",
        "description": "NQA 探测路径或目标失败。",
        "discriminator": "以探测路径为对象；需核对源目、路径、失败率和替代路径。",
        "confidence": "low",
    },
    "net.port.link_down": {
        "types": ["net.port.down"],
        "name": "端口链路中断",
        "description": "端口进入 Down 状态，链路或端口服务持续中断。",
        "discriminator": "以端口为对象；需核对端口状态、对端端口、管理性关断、链路事件和中断持续时间。",
        "confidence": "high",
    },
    "net.port.flapping": {
        "types": ["net.port.flapping"],
        "name": "端口链路震荡",
        "description": "端口反复 Up/Down，链路状态不稳定。",
        "discriminator": "以端口为对象；需核对震荡次数、时间窗、对端状态、光/电缆和协商状态。",
        "confidence": "high",
    },
    "net.port.up_event": {
        "types": ["net.port.up_event"],
        "name": "端口 Up 事件",
        "description": "端口进入 Up 状态，通常表示恢复或状态迁移，不是持续故障态。",
        "discriminator": "以端口为对象；需核对恢复时序、触发来源和管理性操作。事件不参与因果传播。",
        "confidence": "high",
        "confidence": "high",
    },
    "net.external_event.unclassified": {
        "types": ["net.external_event.unclassified", "net.syslog.level.high", "net.ib.system_event"],
        "name": "外部事件未归类",
        "description": "依赖外部 syslog、trap 或 IB 规则库才能确定故障本体的网络事件。",
        "discriminator": "当前仅有通道或系统事件入口；必须解析外部规则后再归入真实故障类型，不作为最终 L2 type。",
        "confidence": "blocked",
    },
}

EXTRA_FAMILIES = {
    "net.line.traffic.anomaly": {
        "types": ["net.line.traffic.anomaly"],
        "name": "专线流量异常",
        "description": "专线对象出现流量超限、掉零、突降或突增等承载状态异常。",
        "discriminator": "以专线为对象；需核对专线两端、方向、基线、承载业务和路由状态。高、掉零、突增、突降均为观测判别。",
        "confidence": "review_required",
    },
    "net.exit.traffic.anomaly": {
        "types": ["net.exit.traffic.anomaly"],
        "name": "出口流量异常",
        "description": "出口对象出现流量超限、掉零、突降或突增等承载状态异常。",
        "discriminator": "以出口为对象；需核对出口、方向、基线、承载业务和上下游链路。高、掉零、突增、突降均为观测判别。",
        "confidence": "review_required",
    },
}

FAMILIES.update(EXTRA_FAMILIES)


def main():
    summary_path = MODULE / "generated/review/network_type_summary.csv"
    output_path = MODULE / "generated/review/network_type_families.csv"
    rows = list(csv.DictReader(summary_path.open(encoding="utf-8")))
    type_to_row = {row["candidate_fault_type"]: row for row in rows}
    mapped = {fault_type for family in FAMILIES.values() for fault_type in family["types"]}
    missing = sorted(set(type_to_row) - mapped)
    if missing:
        raise SystemExit(f"候选类型未归入类型族: {missing}")

    fields = [
        "domain", "family_type", "family_name", "fault_description", "discriminator",
        "rule_count", "enabled_count", "max_severity_normalized", "confidence",
        "candidate_types", "example_rules", "review_order",
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for order, (family_type, family) in enumerate(FAMILIES.items(), 1):
            members = [type_to_row[fault_type] for fault_type in family["types"]]
            writer.writerow({
                "domain": "network",
                "family_type": family_type,
                "family_name": family["name"],
                "fault_description": family["description"],
                "discriminator": family["discriminator"],
                "rule_count": sum(int(row["rule_count"]) for row in members),
                "enabled_count": sum(int(row["enabled_count"]) for row in members),
                "max_severity_normalized": min(row["max_severity_normalized"] for row in members),
                "confidence": family["confidence"],
                "candidate_types": "|".join(family["types"]),
                "example_rules": " | ".join(row["example_rules"] for row in members[:3]),
                "review_order": order,
            })
    print(f"网络类型族 {len(FAMILIES)} 个写入 {output_path}")


if __name__ == "__main__":
    main()
