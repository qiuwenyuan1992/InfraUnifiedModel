#!/usr/bin/env python3
"""生成网络告警规则到候选故障类型的草稿映射。"""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1]


FAULT_TYPE_DRAFTS = {
    "net.acl.resource.exhausted": ("ACL 资源耗尽", "设备 ACL 表项或策略资源接近或达到容量上限，可能导致新增策略失败或转发策略不生效。", "规则名包含 ACL 资源异常；需核对设备型号、ACL 表项占用和策略下发失败记录。"),
    "net.card.fault": ("板卡故障", "设备业务板或接口卡硬件异常，可能导致板卡上端口或转发能力不可用。", "规则名包含板卡异常；需核对板卡在位状态、硬件告警和所属端口状态。"),
    "net.card.reboot": ("板卡重启", "设备板卡发生重启，板上业务会中断并重新加载。", "规则名包含板卡重启；需核对重启时间、板卡状态和业务恢复时间。"),
    "net.control_plane.switchover": ("主控板切换", "设备主控板发生主备切换，控制面处理可能短暂中断。", "规则名包含主控板切换；需核对主备主控状态、切换原因、切换时间和主动/被动切换证据。当前规则名仅能判断切换动作，主动/被动切换待外部规则确认。"),
    "net.device.clock.abnormal": ("设备时钟异常", "设备系统时钟同步或时钟源异常，可能影响日志时序和依赖时间的协议计算。", "规则名包含时钟异常；需核对 NTP/同步状态和时钟偏差。"),
    "net.device.config.abnormal": ("设备配置异常", "设备配置下发、提交或运行配置出现异常，可能影响预期转发行为。", "规则名包含配置异常；需核对配置变更记录与运行配置差异。"),
    "net.device.cpu.high": ("设备 CPU 使用率过高", "设备控制面 CPU 使用率超过阈值，可能导致协议报文处理延迟或控制面不可响应。", "CPU 使用率阈值触发或规则名包含 CPU 异常；需核对进程 CPU、协议报文速率和管理面响应。"),
    "net.device.ecc.error": ("设备内存 ECC 错误", "设备内存出现可纠正或不可纠正 ECC 错误，可能预示硬件劣化。", "规则名包含 ECC 异常；需核对错误次数、可纠正性和内存位置。"),
    "net.device.fan.fault": ("设备风扇故障", "设备风扇异常或转速不足，散热能力下降。", "规则名包含风扇异常；需核对风扇状态、转速和进风温度趋势。"),
    "net.device.memory.high": ("设备内存使用率过高", "设备内存占用超过阈值，可能导致进程异常或控制面功能退化。", "内存使用率阈值触发或规则名包含内存异常；需核对进程内存和内存泄漏趋势。"),
    "net.device.process.abnormal": ("设备进程异常", "设备系统或管理进程运行异常，可能影响管理面或局部服务。", "规则名包含进程异常；需核对进程状态、退出记录和重启行为。"),
    "net.device.psu.fault": ("设备电源故障", "设备电源模块故障或输入异常，在冗余不足时可能导致设备停机。", "规则名包含电源异常；需核对电源在位、输入状态和冗余配置。"),
    "net.device.system.abnormal": ("设备系统异常", "设备系统级功能异常，需结合具体系统日志定位影响面。", "规则名包含系统异常；该类型过泛，需结合外部规则内容进一步细分。"),
    "net.device.temperature.high": ("设备温度过高", "设备温度超过告警阈值，可能触发降频、关机或硬件损伤。", "规则名包含温度异常；需核对测点位置、温度趋势和散热状态。"),
    "net.firewall.ha.state.abnormal": ("防火墙 HA 状态异常", "防火墙高可用状态异常，可能影响主备切换和业务连续性。", "规则名包含 HA 状态异常；需核对主备状态、心跳和切换记录。"),
    "net.firewall.session.create_rate.high": ("防火墙新建会话速率过高", "防火墙新建会话速率超过阈值，可能耗尽会话资源。", "新建会话数阈值触发；需核对会话来源、业务增长和攻击可能。"),
    "net.firewall.session.total.high": ("防火墙总会话数过高", "防火墙总会话数超过阈值，可能影响新建会话处理。", "总会话数阈值触发；需核对会话表占用和 Top 会话来源。"),
    "net.firewall.tunnel.abnormal": ("防火墙隧道异常", "防火墙隧道状态或承载能力异常。", "规则名包含隧道异常；需核对隧道状态、流量和对端连通性。"),
    "net.device.resource_capacity.high": ("设备资源容量过高", "设备硬件资源、会话表或队列等容量型资源占用异常。", "以资源容量为对象；需核对资源类型、占用、容量和限制策略。语义过泛的类型须结合外部规则细分。"),
    "net.ib.system_event": ("IB 系统事件", "InfiniBand 系统推送的告警事件。", "来自 IB 系统推送；当前只有事件入口，具体语义依赖外部规则。"),
    "net.ip.conflict": ("IP 地址冲突", "网络中出现相同 IP 地址，可能导致地址不可用或流量异常。", "规则名包含地址冲突；需核对冲突地址、ARP 记录和所属设备。"),
    "net.link.bit_error_rate.high": ("链路误码率过高", "链路比特误码率超过阈值，可能造成丢包或性能下降。", "规则名包含比特误码率异常；需核对接口误码计数和光/电链路质量。"),
    "net.line.latency.high": ("金融专线延迟过高", "金融专线往返延迟超过阈值。", "规则名包含延迟异常；需核对专线、探测路径和延迟数值。"),
    "net.line.packet_loss.high": ("金融专线丢包过高", "金融专线丢包率超过阈值。", "规则名包含丢包超限；需核对丢包率、专线和探测路径。"),
    "net.line.reachability.fail": ("金融专线中断", "金融专线探活或业务通道中断。", "规则名包含专线中断；需核对专线两端、路由和承载业务。"),
    "net.mac_table.abnormal": ("MAC 地址表异常", "设备 MAC 地址表容量、学习或老化异常。", "规则名包含 MAC 地址表异常；需核对表项占用、学习异常和漂移记录。"),
    "net.management.snmp.abnormal": ("SNMP 管理通道异常", "设备 SNMP 服务或管理通道异常。", "规则名包含 SNMP 异常；需核对 SNMP 进程、团体字/权限和采集连通性。"),
    "net.multicast.abnormal": ("组播异常", "组播协议、表项或转发异常。", "规则名包含组播异常；需核对 PIM/IGMP 状态和组播表项。"),
    "net.nat.service.abnormal": ("NAT 服务异常", "设备 NAT 转换服务异常，可能影响依赖地址转换的业务。", "规则名包含 NAT 服务异常；需核对 NAT 规则、会话和转换失败记录。"),
    "net.nq_finance.generic": ("金融专线质量异常", "金融专线质量指标异常，当前无法从规则名唯一判断是丢包、延迟或其他质量维度。", "来自 nq_finance；需核对指标字段、阈值单位和外部规则定义。"),
    "net.optical.performance.abnormal": ("光模块性能异常", "光模块光功率、温度或偏置电流等性能指标异常。", "规则名包含光模块性能异常；需核对 DOM 指标和光口状态。"),
    "net.port.crc_error": ("端口 CRC 错误", "端口接收或转发报文出现 CRC 错误，通常指示链路质量劣化。", "CRC 计数阈值触发；需核对端口、对端端口和光模块/线缆状态。"),
    "net.port.down": ("端口 Down", "端口进入 Down 状态，链路或端口服务中断。", "规则名包含端口 DOWN；需核对端口状态、对端端口、管理性关断和链路事件。"),
    "net.port.flapping": ("端口震荡", "端口反复 Up/Down，状态不稳定。", "规则名包含端口 FLAPING 或 updown 异常；需核对震荡次数、时间窗和对端状态。"),
    "net.port.drop.high": ("端口丢包过高", "端口出方向或收方向丢包计数超过阈值。", "端口 DROP 阈值触发；需核对丢包方向、队列和链路负载。"),
    "net.port.queue_drop.high": ("端口队列丢包过高", "指定端口队列丢包计数超过阈值。", "队列 DROP 阈值触发；需核对队列号、队列深度和业务流量。"),
    "net.external_event.unclassified": ("外部事件未归类", "依赖外部 syslog、trap 或 IB 规则库才能确定故障本体的网络事件。", "当前仅有泛化状态、日志级别或系统事件入口；必须解析外部规则后再归入真实故障类型。"),
    "net.port.up_event": ("端口 Up 事件", "端口进入 Up 状态，通常表示恢复或状态迁移，不是持续故障态。", "规则名包含端口 UP；需核对恢复时序、触发来源和管理性操作。"),
    "net.probe.nqa.fail": ("NQA 探测失败", "NQA 探测路径或目标异常，探测结果失败。", "规则名包含 NQA 检测异常；需核对探测源目、路径和失败率。"),
    "net.protocol.bfd.down": ("BFD 会话中断", "BFD 会话 Down，可能预示链路或邻居故障。", "规则名包含 BFD 异常；需核对 BFD 会话状态、绑定接口和邻居状态。"),
    "net.protocol.bgp.peer.abnormal": ("BGP 邻居异常", "BGP 邻居状态异常或会话中断。", "规则名包含 BGP 邻居异常；需核对邻居状态、established 时间和路由变化。"),
    "net.protocol.isis.neighbor.abnormal": ("ISIS 邻居异常", "ISIS 邻居关系异常。", "规则名包含 ISIS 邻居异常；需核对 ISIS 邻居状态和链路状态。"),
    "net.protocol.m_lag.abnormal": ("M-LAG 异常", "M-LAG 状态或成员链路异常。", "规则名包含 M-LAG 异常；需核对 peer-link、keepalive 和成员口状态。"),
    "net.protocol.ospf.neighbor.abnormal": ("OSPF 邻居异常", "OSPF 邻居关系异常。", "规则名包含 OSPF 邻居异常；需核对邻居状态、Hello 和链路质量。"),
    "net.protocol.stp.abnormal": ("STP 异常", "生成树协议状态或拓扑变化异常。", "规则名包含 STP 异常；需核对端口角色、拓扑变化和根桥状态。"),
    "net.qos.drop.high": ("QoS 丢包过高", "QoS 策略导致丢包计数超过阈值。", "规则名包含 QOS 丢包；需核对策略、队列和匹配流量。"),
    "net.queue.traffic.high": ("队列流量过高", "指定队列流量超过阈值。", "队列流量阈值触发；需核对队列号、流量方向和业务类型。"),
    "net.reachability.probe.fail": ("设备探活失败", "带内或带外探活失败，设备可达性异常。", "探活结果为失败；需区分带内/带外、探测目标和替代路径。"),
    "net.routing.table.abnormal": ("路由表异常", "设备路由表容量或路由学习异常。", "规则名包含路由表异常；需核对表项数量、路由来源和丢失路由。"),
    "net.security.attack_or_scan": ("攻击或扫描行为", "设备检测到攻击、扫描等安全行为。", "规则名包含攻击或扫描；需核对来源、目的、速率和设备类型。"),
    "net.stack.abnormal": ("堆叠异常", "设备堆叠状态或成员异常。", "规则名包含堆叠异常；需核对堆叠成员、堆叠链路和主备状态。"),
    "net.syslog.generic": ("设备系统日志异常", "设备系统日志触发告警，具体故障语义依赖外部规则。", "仅能识别为 syslog 告警；需解析外部规则内容后再细分。"),
    "net.syslog.level.high": ("系统日志级别过高", "设备产生高于阈值级别的系统日志。", "规则名包含 SYSLOG-Level；需核对日志级别、模块和内容。"),
    "net.traffic.burst": ("流量微突发", "端口或链路出现短时突发流量，可能造成队列拥塞和时延上升。", "毫秒级或微突发流量策略触发；需核对瞬时速率、队列和丢包。"),
    "net.device.dataplane.integrity.anomaly": ("设备数据面完整性异常", "设备数据面收发包守恒检测异常，反映转发路径可能丢包或收发不对称。", "包守恒策略触发；需核对设备、端口、收发包数和业务路径。"),
    "net.exit.traffic.anomaly": ("出口流量异常", "出口对象出现流量超限、掉零、突降或突增等承载状态异常。", "以出口为对象；需核对出口、方向、基线、承载业务和上下游链路。"),
    "net.line.traffic.anomaly": ("专线流量异常", "专线对象出现流量超限、掉零、突降或突增等承载状态异常。", "以专线为对象；需核对专线两端、方向、基线、承载业务和路由状态。"),
    "net.port.traffic.anomaly": ("端口流量异常", "端口对象出现流量超限、掉零、突降、突增或微突发等承载状态异常。", "以端口为对象；需核对端口、方向、阈值、基线和队列状态。"),
    "net.port_group.traffic.anomaly": ("端口组流量异常", "端口组对象出现流量超限、掉零、突降或突增等承载状态异常。", "以端口组为对象；需核对组成员、方向、基线和成员口状态。"),
    "net.traffic.sudden_drop": ("流量突降", "流量相对基线或前一窗口显著下降。", "规则名包含陡降、环比下降；需核对基线、方向和业务影响。"),
    "net.traffic.surge": ("流量突增", "流量相对基线或阈值显著上升。", "规则名包含突增；需核对流量方向、来源业务和队列状态。"),
    "net.traffic.zero": ("流量掉零", "原本有流量的端口、专线或出口流量降为零。", "规则名包含掉零或掉0；需核对承载业务、端口状态和路由状态。"),
    "net.vpn.state.abnormal": ("VPN 状态异常", "VPN 实例或隧道状态异常。", "规则名包含 VPN 状态异常；需核对实例状态和承载业务。"),
    "net.vpn.traffic.high": ("VPN 流量超限", "VPN 实例流量超过阈值。", "VPN 流量阈值触发；需核对实例、方向和业务流量。"),
    "net.wdm.hardware.fault": ("波分硬件故障", "波分设备硬件模块故障。", "规则名包含波分硬件故障；需核对单板、模块和设备告警。"),
    "net.wdm.line.fault": ("波分线路故障", "波分线路或光层通道故障。", "规则名包含波分线路故障；需核对光功率、OTN 告警和通道状态。"),
    "net.wdm.other.abnormal": ("波分其他告警", "波分设备告警未归入业务、倒换、硬件、线路或端口类别。", "仅能识别为波分其他告警；需解析外部规则内容。"),
    "net.wdm.port.fault": ("波分端口故障", "波分端口或端口侧通道故障。", "规则名包含波分端口故障；需核对端口状态和光层告警。"),
    "net.wdm.protection_switch.abnormal": ("波分倒换异常", "波分保护倒换异常或发生倒换。", "规则名包含波分倒换故障；需核对倒换原因、方向和保护组状态。"),
    "net.wdm.service.abnormal": ("波分业务告警", "波分业务通道或承载业务异常。", "规则名包含波分业务告警；需核对业务通道和保护状态。"),
}

FAULT_STATES = {
    "net.port.crc_error": "degrade",
    "net.port.drop.high": "degrade",
    "net.port.queue_drop.high": "degrade",
    "net.qos.drop.high": "degrade",
    "net.link.bit_error_rate.high": "degrade",
    "net.line.packet_loss.high": "degrade",
    "net.line.latency.high": "degrade",
    "net.optical.performance.abnormal": "degrade",
    "net.device.cpu.high": "risk",
    "net.device.memory.high": "risk",
    "net.device.temperature.high": "degrade",
    "net.device.resource_capacity.high": "risk",
    "net.firewall.session.create_rate.high": "risk",
    "net.firewall.session.total.high": "risk",
    "net.acl.resource.exhausted": "risk",
    "net.vpn.traffic.high": "risk",
    "net.control_plane.switchover": "protective",
    "net.wdm.protection_switch.abnormal": "fault",
    "net.port.up_event": "recovery",
    "net.port.traffic.anomaly": "risk",
    "net.line.traffic.anomaly": "risk",
    "net.exit.traffic.anomaly": "risk",
    "net.traffic.burst": "risk",
    "net.traffic.surge": "risk",
    "net.traffic.zero": None,
    "net.traffic.sudden_drop": None,
    "net.card.reboot": None,
    "net.device.ecc.error": None,
    "net.probe.nqa.fail": None,
    "net.security.attack_or_scan": None,
    "net.external_event.unclassified": None,
    "net.ib.system_event": None,
    "net.syslog.level.high": None,
    "net.device.system.abnormal": None,
}

TRAFFIC_CATEGORIES = {
    "traffic_dci",
    "traffic_export",
    "traffic_finance",
    "traffic_port",
    "traffic_port_group_queue",
    "traffic_port_group_sum",
    "telemetry_normal",
}

# 流量对象类型同时承载阈值、掉零、突降、突增和采集策略，状态必须按规则名判定。
TRAFFIC_OBJECT_TYPES = {
    "net.port.traffic.anomaly",
    "net.line.traffic.anomaly",
    "net.exit.traffic.anomaly",
}


def traffic_state_override(rule_name, fault_type):
    """返回 (是否覆盖, 覆盖后的 fault_state, 追加的 ambiguity)。"""
    if fault_type not in TRAFFIC_OBJECT_TYPES:
        return False, None, ""
    if "掉零" in rule_name or "掉0" in rule_name:
        return True, None, "traffic_zero_or_drop_review"
    if any(keyword in rule_name for keyword in ("陡降", "徒降", "环比下降")):
        return True, None, "traffic_zero_or_drop_review"
    if "突增" in rule_name:
        return True, "risk", ""
    if "队列" in rule_name:
        return True, "risk", ""
    if "中断" in rule_name or "探活" in rule_name:
        return True, "fault", ""
    if any(keyword in rule_name for keyword in ("超", "高", "低", "使用率", "利用率", "%", "告警")):
        return True, "risk", ""
    if any(keyword in rule_name for keyword in ("采集", "Telemetry", "1分钟", "5分钟", "10s")):
        return True, "risk", ""
    return True, None, "traffic_rule_condition_review"


def fault_state_for(fault_type):
    return FAULT_STATES.get(fault_type, "fault")


def classify_syslog(name):
    pairs = (
        (("BGP邻居",), "net.protocol.bgp.peer.abnormal"),
        (("BFD",), "net.protocol.bfd.down"),
        (("OSPF",), "net.protocol.ospf.neighbor.abnormal"),
        (("ISIS",), "net.protocol.isis.neighbor.abnormal"),
        (("STP",), "net.protocol.stp.abnormal"),
        (("M-LAG",), "net.protocol.m_lag.abnormal"),
        (("NQA",), "net.probe.nqa.fail"),
        (("HA状态",), "net.firewall.ha.state.abnormal"),
        (("隧道",), "net.firewall.tunnel.abnormal"),
        (("NAT",), "net.nat.service.abnormal"),
        (("ACL资源",), "net.acl.resource.exhausted"),
        (("路由表",), "net.routing.table.abnormal"),
        (("组播",), "net.multicast.abnormal"),
        (("MAC地址表",), "net.mac_table.abnormal"),
        (("地址冲突",), "net.ip.conflict"),
        (("端口FLAPING", "端口updown"), "net.port.flapping"),
        (("端口DOWN",), "net.port.down"),
        (("端口UP",), "net.port.up_event"),
        (("端口状态", "端口异常"), "net.external_event.unclassified"),
        (("光模块性能",), "net.optical.performance.abnormal"),
        (("比特误码率",), "net.link.bit_error_rate.high"),
        (("QOS丢包",), "net.qos.drop.high"),
        (("板卡重启",), "net.card.reboot"),
        (("板卡异常",), "net.card.fault"),
        (("主控板切换",), "net.control_plane.switchover"),
        (("堆叠",), "net.stack.abnormal"),
        (("电源",), "net.device.psu.fault"),
        (("风扇",), "net.device.fan.fault"),
        (("温度",), "net.device.temperature.high"),
        (("CPU异常",), "net.device.cpu.high"),
        (("内存异常",), "net.device.memory.high"),
        (("ECC",), "net.device.ecc.error"),
        (("时钟",), "net.device.clock.abnormal"),
        (("SNMP",), "net.management.snmp.abnormal"),
        (("进程",), "net.device.process.abnormal"),
        (("配置",), "net.device.config.abnormal"),
        (("系统",), "net.device.system.abnormal"),
        (("攻击", "扫描"), "net.security.attack_or_scan"),
        (("SYSLOG-Level",), "net.syslog.level.high"),
        (("硬件资源",), "net.external_event.unclassified"),
    )
    for keywords, fault_type in pairs:
        if any(keyword in name for keyword in keywords):
            if fault_type in ("net.external_event.unclassified", "net.device.system.abnormal", "net.syslog.level.high"):
                return fault_type, "", "external_rule_only"
            return fault_type, "", ""
    return "net.external_event.unclassified", "", "external_rule_only"


def classify_traffic(name, category):
    if category == "traffic_port":
        object_type = "net.port.traffic.anomaly"
    elif category in ("traffic_finance", "traffic_dci"):
        object_type = "net.line.traffic.anomaly"
    elif category == "traffic_export":
        object_type = "net.exit.traffic.anomaly"
    elif "出口" in name:
        object_type = "net.exit.traffic.anomaly"
    elif "专线" in name:
        object_type = "net.line.traffic.anomaly"
    elif "队列" in name or category == "traffic_port_group_queue":
        object_type = "net.port.traffic.anomaly"
    elif category == "traffic_port_group_sum" or category == "traffic_port_group_queue" or "端口组" in name:
        object_type = "net.exit.traffic.anomaly"
    else:
        object_type = "net.port.traffic.anomaly"
    if "专线" in name and category in ("traffic_export", "traffic_port_group_sum"):
        object_type = "net.line.traffic.anomaly"
    if "掉零" in name or "掉0" in name:
        return object_type, "", ""
    if "陡降" in name or "徒降" in name or "环比下降" in name:
        return object_type, "", ""
    if "突增" in name:
        return object_type, "", ""
    if "队列流量" in name or category == "traffic_port_group_queue":
        return object_type, "", ""
    if "专线" in name and ("中断" in name or "探活" in name):
        return "net.line.reachability.fail", "", ""
    if "丢包" in name:
        return "net.line.packet_loss.high", "", ""
    if "延迟" in name:
        return "net.line.latency.high", "", ""
    return object_type, "", ""


def classify(row):
    category = row["source_category"]
    name = row["rule_name"]
    subtype = ""
    ambiguity = ""
    if category == "cpu_usage":
        fault_type = "net.device.cpu.high"
    elif category == "memory_usage":
        fault_type = "net.device.memory.high"
    elif category == "crc":
        fault_type = "net.port.crc_error"
    elif category == "burst_traffic":
        fault_type = "net.traffic.burst"
    elif category == "concurrency":
        fault_type = "net.firewall.session.create_rate.high"
    elif category == "session":
        fault_type = "net.firewall.session.total.high"
    elif category == "ping":
        fault_type = "net.reachability.probe.fail"
        if "带内" in name:
            subtype = "inband"
        elif "带外" in name:
            subtype = "outband"
    elif category == "pkg_monitor":
        fault_type = "net.device.dataplane.integrity.anomaly"
    elif category == "port_drop":
        fault_type = "net.port.drop.high"
    elif category == "port_queue_drop":
        fault_type = "net.port.queue_drop.high"
    elif category == "vpn":
        if "流量" in name:
            fault_type = "net.vpn.traffic.high"
        else:
            fault_type = "net.vpn.state.abnormal"
    elif category == "wdm_syslog":
        if "业务" in name:
            fault_type = "net.wdm.service.abnormal"
        elif "倒换" in name:
            fault_type = "net.wdm.protection_switch.abnormal"
        elif "硬件" in name:
            fault_type = "net.wdm.hardware.fault"
        elif "线路" in name:
            fault_type = "net.wdm.line.fault"
        elif "端口" in name:
            fault_type = "net.wdm.port.fault"
        else:
            fault_type = "net.wdm.other.abnormal"
    elif category == "syslog":
        fault_type, subtype, ambiguity = classify_syslog(name)
    elif category in (
        "traffic_dci",
        "traffic_export",
        "traffic_finance",
        "traffic_port",
        "traffic_port_group_queue",
        "traffic_port_group_sum",
        "telemetry_normal",
    ):
        fault_type, subtype, ambiguity = classify_traffic(name, category)
    elif category == "ib_alarm":
        fault_type = "net.ib.system_event"
        ambiguity = "external_rule_only"
    elif category == "nq_finance":
        fault_type, subtype, ambiguity = classify_traffic(name, category)
        if fault_type == "net.traffic.high":
            fault_type = "net.line.traffic.anomaly"
            ambiguity = "threshold_semantics_unclear"
    else:
        fault_type = "net.unknown"
        ambiguity = "unclassified"

    scope = "test" if "【测试】" in name or "【自监控勿删】" in name or "告警通道测试" in name else "production"
    overridden, _, state_ambiguity = traffic_state_override(name, fault_type)
    if state_ambiguity and not ambiguity:
        ambiguity = state_ambiguity
    return fault_type, subtype, ambiguity, scope


def signal_text(row):
    return "; ".join(
        f"{item['path'] or '<missing path>'} {item['operator'] or ''} {item['value']}".strip()
        for item in row["observed_features"]["signals"]
    )


def main():
    rows = []
    for line in (MODULE / "generated/alert_rules.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["domain"] == "network":
            rows.append(row)
    output_dir = MODULE / "generated/review"
    output_dir.mkdir(parents=True, exist_ok=True)
    detail_path = output_dir / "network_rule_type_draft.csv"
    summary_path = output_dir / "network_type_summary.csv"
    fields = [
        "record_uid", "source_rule_id", "rule_name", "source_category", "channel",
        "enabled", "severity_source", "severity_normalized", "candidate_fault_type",
        "fault_type_name", "fault_description", "discriminator", "is_fault_state",
        "fault_state", "fault_domain", "cross_domain_ref",
        "source_fault_type", "source_fault_part",
        "subtype", "ambiguity", "analysis_scope", "trigger_signal", "raw_ref",
    ]
    with detail_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            fault_type, subtype, ambiguity, scope = classify(row)
            if scope == "test":
                continue
            overridden, override_state, state_ambiguity = traffic_state_override(
                row["rule_name"], fault_type
            )
            fault_state = override_state if overridden else fault_state_for(fault_type)
            if state_ambiguity and not ambiguity:
                ambiguity = state_ambiguity
            if not fault_state and not ambiguity:
                ambiguity = {
                    "net.card.reboot": "reboot_reason_pending",
                    "net.device.ecc.error": "ecc_type_unknown",
                    "net.probe.nqa.fail": "probe_semantics_pending",
                    "net.security.attack_or_scan": "security_impact_pending",
                    "net.device.system.abnormal": "external_rule_only",
                }.get(fault_type, "")
            observed = row["observed_features"]
            writer.writerow({
                "record_uid": row["record_uid"],
                "source_rule_id": row["source_rule_id"],
                "rule_name": row["rule_name"],
                "source_category": row["source_category"],
                "channel": row["channel"],
                "enabled": row["status"]["enabled"],
                "severity_source": row["severity"]["source_value"],
                "severity_normalized": row["severity"]["normalized"] or "",
                "candidate_fault_type": fault_type,
                "fault_type_name": FAULT_TYPE_DRAFTS[fault_type][0],
                "fault_description": FAULT_TYPE_DRAFTS[fault_type][1],
                "discriminator": FAULT_TYPE_DRAFTS[fault_type][2],
                "is_fault_state": int((fault_state or "") == "fault"),
                "fault_state": fault_state or "",
                "fault_domain": "network",
                "cross_domain_ref": "",
                "source_fault_type": observed.get("fault_type") or "",
                "source_fault_part": observed.get("fault_part") or "",
                "subtype": subtype,
                "ambiguity": ambiguity,
                "analysis_scope": scope,
                "trigger_signal": signal_text(row),
                "raw_ref": row["raw_ref"],
            })

    grouped = defaultdict(list)
    for row in rows:
        fault_type, subtype, ambiguity, scope = classify(row)
        overridden, override_state, state_ambiguity = traffic_state_override(
            row["rule_name"], fault_type
        )
        if overridden:
            fault_state = override_state
        else:
            fault_state = fault_state_for(fault_type)
        if state_ambiguity and not ambiguity:
            ambiguity = state_ambiguity
        if not fault_state and not ambiguity:
            ambiguity = {
                "net.card.reboot": "reboot_reason_pending",
                "net.device.ecc.error": "ecc_type_unknown",
                "net.probe.nqa.fail": "probe_semantics_pending",
                "net.security.attack_or_scan": "security_impact_pending",
                "net.device.system.abnormal": "external_rule_only",
            }.get(fault_type, "")
        if scope == "production":
            grouped[fault_type].append((row, subtype, ambiguity, fault_state))
    summary_fields = [
        "domain", "candidate_fault_type", "rule_count", "enabled_count",
        "fault_type_name", "fault_description", "discriminator", "is_fault_state",
        "fault_rule_count", "enabled_fault_rule_count", "fault_state",
        "state_is_mixed", "state_distribution", "state_distribution_in_domain",
        "cross_domain_state_distribution", "fault_domain", "cross_domain_refs",
        "cross_domain_rule_count",
        "source_categories", "max_severity_normalized", "example_rules", "ambiguity_count",
    ]
    with summary_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=summary_fields)
        writer.writeheader()
        for fault_type, items in sorted(grouped.items()):
            state_counts = Counter(item[3] or "" for item in items)
            fault_state = state_counts.most_common(1)[0][0]
            state_distribution = "|".join(
                f"{state or 'unresolved'}:{count}" for state, count in sorted(
                    state_counts.items(),
                    key=lambda item: (item[0] == "", item[0]),
                )
            )
            mixed = len(state_counts) > 1
            writer.writerow({
                "domain": "network",
                "candidate_fault_type": fault_type,
                "fault_type_name": FAULT_TYPE_DRAFTS[fault_type][0],
                "fault_description": FAULT_TYPE_DRAFTS[fault_type][1],
                "discriminator": FAULT_TYPE_DRAFTS[fault_type][2],
                "is_fault_state": "" if mixed else int(fault_state == "fault"),
                "fault_rule_count": state_counts.get("fault", 0),
                "enabled_fault_rule_count": sum(
                    item[0]["status"]["enabled"] and item[3] == "fault" for item in items
                ),
                "fault_state": "" if mixed else fault_state,
                "state_is_mixed": int(mixed),
                "state_distribution": state_distribution,
                "state_distribution_in_domain": state_distribution,
                "cross_domain_state_distribution": "",
                "fault_domain": "network",
                "cross_domain_refs": "",
                "cross_domain_rule_count": 0,
                "rule_count": len(items),
                "enabled_count": sum(item[0]["status"]["enabled"] for item in items),
                "source_categories": "|".join(sorted({item[0]["source_category"] for item in items})),
                "max_severity_normalized": min(
                    item[0]["severity"]["normalized"] or "P9" for item in items
                ),
                "example_rules": " | ".join(item[0]["rule_name"] for item in items[:3]),
                "ambiguity_count": sum(bool(item[2]) for item in items),
            })
    production_count = sum(classify(row)[3] == "production" for row in rows)
    non_alarm_count = sum(classify(row)[3] == "non_alarm" for row in rows)
    print(
        f"网络生产告警规则 {production_count} 条、非告警规则 {non_alarm_count} 条写入 {detail_path}"
    )
    print(f"生产规则候选类型统计 {len(grouped)} 个写入 {summary_path}")


if __name__ == "__main__":
    main()
