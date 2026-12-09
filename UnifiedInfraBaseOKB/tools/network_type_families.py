#!/usr/bin/env python3
"""生成网络域第一轮人工审核类型族。"""

import csv
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1]


FAMILIES = {
    "net.port.congestion": {
        "types": ["net.port.queue_drop.high", "net.qos.drop.high"],
        "name": "端口拥塞",
        "description": "端口队列或 QoS 丢包异常，指向端口转发路径拥塞。",
        "discriminator": "以端口队列或 QoS 策略为对象；核对队列号、队列深度、丢弃方向、限速策略和业务流量，区分拥塞本体与承载流量症状。",
        "confidence": "medium",
    },
    "net.device.reachability.fail": {
        "types": ["net.reachability.probe.fail", "net.probe.nqa.fail"],
        "name": "设备探活失败",
        "description": "带内、带外或 NQA 探活失败，目标设备或探测路径可达性异常。",
        "discriminator": "以设备/探测路径为对象；需区分探测方式、带内/带外、源目路径、替代路径和管理通道。NQA 是观测方式，fault_state 为空，是否故障由路径和业务影响判定。",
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
    "net.card.fault": {
        "types": ["net.card.fault", "net.card.reboot"],
        "name": "网络设备板卡故障与重启事件",
        "description": "网络设备板卡出现异常或故障，或板卡发生重启。重启是同一板卡本体的状态迁移事件，不是独立故障本体。",
        "discriminator": "以板卡为对象；需核对板卡在位状态、硬件告警、端口归属、冗余状态和重启原因。重启事件 fault_state 为空，是否故障由原因和业务影响判定。",
        "confidence": "high",
    },
    "net.device.fan.fault": {
        "types": ["net.device.fan.fault"],
        "name": "网络设备风扇故障",
        "description": "网络设备风扇故障或散热部件异常。",
        "discriminator": "以风扇为对象；需核对风扇状态、冗余和设备温度。",
        "confidence": "high",
    },
    "net.device.psu.fault": {
        "types": ["net.device.psu.fault"],
        "name": "网络设备电源故障",
        "description": "网络设备电源模块故障或供电异常。",
        "discriminator": "以电源模块为对象；需核对电源状态、冗余、输入电源和供电链路。",
        "confidence": "high",
    },
    "net.device.thermal.abnormal": {
        "types": ["net.device.temperature.high"],
        "name": "网络设备温度异常",
        "description": "网络设备部件温度过高或散热状态异常。",
        "discriminator": "以设备温度为对象；需核对风扇、环境温度、进风口和部件温度。",
        "confidence": "high",
    },
    "net.device.memory.ecc_error": {
        "types": ["net.device.ecc.error"],
        "name": "网络设备内存 ECC 错误",
        "description": "网络设备内存出现 ECC 错误。",
        "discriminator": "以设备内存为对象；需核对 ECC 类型、可纠正/不可纠正、频率和业务影响。",
        "confidence": "high",
        "review_status": "pending",
    },
    "net.device.cpu_resource.abnormal": {
        "types": ["net.device.cpu.high"],
        "name": "网络设备 CPU 资源过高",
        "description": "设备控制面 CPU 使用率过高，可能影响协议报文处理和管理面响应。",
        "discriminator": "以设备 CPU 为对象；需核对进程 CPU、协议报文速率、控制面延迟和管理面响应。",
        "confidence": "high",
    },
    "net.device.memory_resource.abnormal": {
        "types": ["net.device.memory.high"],
        "name": "网络设备内存资源过高",
        "description": "设备内存使用率过高，可能影响进程稳定性和控制面功能。",
        "discriminator": "以设备内存为对象；需核对进程内存、增长趋势、泄漏迹象和业务影响。",
        "confidence": "high",
    },
    "net.firewall.session_resource.abnormal": {
        "types": ["net.firewall.session.create_rate.high", "net.firewall.session.total.high"],
        "name": "防火墙会话资源异常",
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
        "review_status": "inactive",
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
        ],
        "name": "波分系统故障",
        "description": "波分硬件、线路、端口、保护倒换或业务通道异常，按 candidate 区分审核对象。",
        "discriminator": "以波分系统为审核包，按候选类型区分硬件部件、线路/光通道、端口、保护组和业务通道；逐条核对单板状态、光功率、OTN 告警、保护倒换原因和承载业务。",
        "confidence": "medium",
    },
    "net.wdm.other.abnormal": {
        "types": ["net.wdm.other.abnormal"],
        "name": "波分其他告警入口",
        "description": "无法归入硬件、线路、端口、保护或业务通道的波分告警入口。",
        "discriminator": "仅能识别为波分其他告警；需解析外部规则后再归入具体本体。",
        "confidence": "low",
        "review_status": "blocked",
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
    "net.nat.service.abnormal": {
        "types": ["net.nat.service.abnormal"],
        "name": "NAT 服务异常",
        "description": "设备 NAT 转换服务异常，可能影响依赖地址转换的业务。",
        "discriminator": "以 NAT 规则/会话为对象；需核对规则、转换失败记录和承载业务。",
        "confidence": "medium",
    },
    "net.firewall.ha.abnormal": {
        "types": ["net.firewall.ha.state.abnormal"],
        "name": "防火墙 HA 状态异常",
        "description": "防火墙高可用状态异常，可能影响主备切换和业务连续性。",
        "discriminator": "以防火墙 HA 组为对象；需核对主备状态、心跳、切换记录和业务影响。",
        "confidence": "medium",
    },
    "net.firewall.tunnel.abnormal": {
        "types": ["net.firewall.tunnel.abnormal"],
        "name": "防火墙隧道异常",
        "description": "防火墙隧道状态或承载能力异常。",
        "discriminator": "以防火墙隧道为对象；需核对隧道状态、流量和对端连通性。",
        "confidence": "medium",
    },
    "net.vpn.abnormal": {
        "types": ["net.vpn.state.abnormal", "net.vpn.traffic.high"],
        "name": "VPN 实例状态与流量异常",
        "description": "VPN 实例或隧道状态异常，或 VPN 实例流量超限。状态与流量是同一 VPN 本体的不同观测。",
        "discriminator": "以 VPN 实例为对象；需核对实例状态、承载业务、流量方向、阈值和基线。",
        "confidence": "medium",
    },
    "net.multicast.abnormal": {
        "types": ["net.multicast.abnormal"],
        "name": "组播异常",
        "description": "组播协议、表项或转发异常。",
        "discriminator": "以组播组/转发表为对象；需核对 PIM/IGMP 状态、组播表项和接收端。",
        "confidence": "medium",
    },
    "net.security.event": {
        "types": ["net.security.attack_or_scan"],
        "name": "网络安全事件",
        "description": "设备检测到攻击、扫描等安全行为。",
        "discriminator": "以安全事件为对象；需核对来源、目的、速率、设备类型和攻击类型。",
        "confidence": "low",
        "review_status": "pending",
    },
    "net.line.quality.abnormal": {
        "types": ["net.line.packet_loss.high", "net.line.latency.high"],
        "name": "专线质量异常",
        "description": "专线丢包或延迟异常，反映专线传输质量劣化。",
        "discriminator": "以专线为对象；需核对丢包率、延迟、探测路径和两端状态。",
        "confidence": "medium",
    },
    "net.device.software_or_config.abnormal": {
        "types": ["net.device.process.abnormal", "net.device.config.abnormal", "net.device.system.abnormal"],
        "name": "网络设备软件或配置异常",
        "description": "设备进程、配置或系统状态异常。",
        "discriminator": "以软件/配置为对象；需核对进程、配置变更、系统日志和版本状态。语义过泛的类型须结合外部规则细分。",
        "confidence": "low",
        "review_status": "pending",
    },
    "net.ip.conflict": {
        "types": ["net.ip.conflict"],
        "name": "IP 地址冲突",
        "description": "网络中出现重复 IP 地址，可能导致地址不可用或流量异常。",
        "discriminator": "以冲突地址为对象；需核对 ARP 记录、MAC、所属设备和地址分配记录。",
        "confidence": "medium",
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
    "net.port.link_state": {
        "types": ["net.port.down", "net.port.up_event", "net.port.flapping"],
        "name": "端口链路状态异常与恢复",
        "description": "端口进入 Down、重新 Up 或反复 Up/Down。三者是同一端口链路本体的状态迁移，Down 为故障态，Up 为恢复事件，Flapping 为震荡模式。",
        "discriminator": "以端口为对象；需核对端口状态、对端端口、管理性关断、链路事件、中断持续时间和震荡次数/时间窗。Up 事件 fault_state=recovery，不参与故障态聚合。",
        "confidence": "high",
    },
    "net.external_event.unclassified": {
        "types": ["net.external_event.unclassified", "net.syslog.level.high", "net.ib.system_event"],
        "name": "外部事件未归类",
        "description": "依赖外部 syslog、trap 或 IB 规则库才能确定故障本体的网络事件。",
        "discriminator": "当前仅有通道或系统事件入口；必须解析外部规则后再归入真实故障类型，不作为最终 L2 type。",
        "confidence": "low",
        "review_status": "blocked",
    },
}

EXTRA_FAMILIES = {
    "net.port.traffic.anomaly": {
        "types": ["net.port.traffic.anomaly", "net.traffic.burst"],
        "name": "端口流量症状",
        "description": "端口对象出现流量超限、掉零、突降、突增或微突发等承载状态症状。",
        "discriminator": "以端口为对象；核对方向、阈值、基线、队列状态和业务变化。流量症状须归因到拥塞、容量、攻击或业务变化后才能进入 L2 本体。",
        "confidence": "low",
        "review_status": "pending",
    },
    "net.line.traffic.anomaly": {
        "types": ["net.line.traffic.anomaly"],
        "name": "专线流量异常",
        "description": "专线对象出现流量超限、掉零、突降或突增等承载状态异常。",
        "discriminator": "以专线为对象；需核对专线两端、方向、基线、承载业务和路由状态。高、掉零、突增、突降均为观测判别。",
        "confidence": "low",
        "review_status": "pending",
    },
    "net.exit.traffic.anomaly": {
        "types": ["net.exit.traffic.anomaly"],
        "name": "出口流量异常",
        "description": "出口对象出现流量超限、掉零、突降或突增等承载状态异常。",
        "discriminator": "以出口为对象；需核对出口、方向、基线、承载业务和上下游链路。高、掉零、突增、突降均为观测判别。",
        "confidence": "low",
        "review_status": "pending",
    },
}

FAMILIES.update(EXTRA_FAMILIES)

REVIEW_STATUSES = {"active", "pending", "inactive", "blocked"}


def main():
    summary_path = MODULE / "generated/review/network_type_summary.csv"
    output_path = MODULE / "generated/review/network_type_families.csv"
    rows = list(csv.DictReader(summary_path.open(encoding="utf-8")))
    type_to_row = {row["candidate_fault_type"]: row for row in rows}
    all_types = [fault_type for family in FAMILIES.values() for fault_type in family["types"]]
    mapped = set(all_types)
    missing = sorted(set(type_to_row) - mapped)
    if missing:
        raise SystemExit(f"候选类型未归入类型族: {missing}")
    dangling = sorted(mapped - set(type_to_row))
    if dangling:
        raise SystemExit(f"类型族引用了不存在的候选类型: {dangling}")
    duplicates = sorted({fault_type for fault_type in all_types if all_types.count(fault_type) > 1})
    if duplicates:
        raise SystemExit(f"候选类型被多个类型族重复引用: {duplicates}")
    bad_status = sorted(
        family_type
        for family_type, family in FAMILIES.items()
        if family.get("review_status", "active") not in REVIEW_STATUSES
    )
    if bad_status:
        raise SystemExit(f"review_status 不在枚举内: {bad_status}")

    fields = [
        "domain", "family_type", "family_name", "fault_description", "discriminator",
        "rule_count", "enabled_count", "max_severity_normalized", "confidence", "review_status",
        "fault_domain", "cross_domain_refs", "cross_domain_rule_count",
        "candidate_types", "example_rules", "review_order",
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for order, (family_type, family) in enumerate(FAMILIES.items(), 1):
            members = [type_to_row[fault_type] for fault_type in family["types"]]
            cross_refs = sorted({
                ref
                for row in members
                for ref in row.get("cross_domain_refs", "").split("|")
                if ref
            })
            writer.writerow({
                "domain": "network",
                "family_type": f"fam.{family_type}",
                "family_name": family["name"],
                "fault_description": family["description"],
                "discriminator": family["discriminator"],
                "rule_count": sum(int(row["rule_count"]) for row in members),
                "enabled_count": sum(int(row["enabled_count"]) for row in members),
                "max_severity_normalized": min(row["max_severity_normalized"] for row in members),
                "confidence": family["confidence"],
                "review_status": family.get("review_status", "active"),
                "fault_domain": "network",
                "cross_domain_refs": "|".join(cross_refs),
                "cross_domain_rule_count": sum(
                    int(row.get("cross_domain_rule_count") or 0) for row in members
                ),
                "candidate_types": "|".join(family["types"]),
                "example_rules": " | ".join(row["example_rules"] for row in members[:3]),
                "review_order": order,
            })
    print(f"网络类型族 {len(FAMILIES)} 个写入 {output_path}")


if __name__ == "__main__":
    main()
