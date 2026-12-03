#!/usr/bin/env python3
"""生成服务器域第一轮人工审核类型族。"""

import csv
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]

FAMILIES = {
    "server.cpu.compute_fault": {
        "types": ["server.cpu.fault", "server.cpu.state_event"],
        "name": "CPU 部件故障",
        "description": "CPU 部件或处理器状态异常，可能导致宕机或计算任务失败。",
        "discriminator": "以 CPU 槽位为对象；需核对 CPU 状态、温度、微码/固件和厂商 trap 语义；MCE 另走机器检查入口，不在本族预判归属。",
        "confidence": "medium",
    },
    "server.memory.fault_or_error": {
        "types": ["server.memory.hw.fault", "server.memory.ce.high", "server.memory.ue", "server.memory.slot_loss", "server.memory.state_event"],
        "name": "内存硬件与 ECC 错误",
        "description": "内存条故障、配置/接触异常、掉件或 CE/UE ECC 错误。CE 反映可纠正错误，UE 反映不可纠正错误，处置紧迫度不同。",
        "discriminator": "以内存 DIMM/Rank/地址为对象；需核对 CE/UE、错误次数、地址分布、内存位置、scrubbing 记录和掉件表现。UE 不与 CE 合并判断；容量风险另归资源族。",
        "confidence": "medium",
    },
    "server.accelerator.health_fault": {
        "types": ["server.gpu.hw.fault", "server.accelerator.npu.health.degrade", "server.gpu.slot_loss"],
        "name": "GPU/NPU 加速器健康故障",
        "description": "GPU、NPU、MLU 等加速器出现模块故障、健康状态异常、驱动异常或掉卡。",
        "discriminator": "以加速器卡号/芯片为对象；需核对健康状态、模块/驱动错误、复位记录和卡数变化。XID/SXID、显存 ECC、互连故障和热保护不在此族。",
        "confidence": "medium",
    },
    "server.accelerator.memory_error": {
        "types": ["server.gpu.memory.hw_error", "server.gpu.memory.ce.high", "server.gpu.memory.ue"],
        "name": "加速器显存/HBM 错误",
        "description": "GPU/NPU 显存、HBM、SRAM 或片上缓存出现 ECC、重映射、奇偶校验或多比特错误。",
        "discriminator": "以加速器显存/缓存区域为对象；需核对 CE/UE、重映射行、ECC 位置、错误累计和隔离策略。",
        "confidence": "medium",
    },
    "server.accelerator.interconnect_degrade": {
        "types": ["server.gpu.interconnect.link.fail", "server.gpu.nvlink.optical.power.abnormal", "server.gpu.xid.fault"],
        "name": "加速器互连与 XID 异常",
        "description": "NVLink/HCCS 等加速器互连中断，互连光功率异常，或 GPU XID/SXID 指向的驱动/硬件异常。",
        "discriminator": "以互连链路或 GPU 实例为对象；需核对 lane 状态、光功率、XID 编码、驱动版本和复位记录。XID 是驱动错误码，需映射到具体根因。",
        "confidence": "medium",
    },
    "server.thermal_cooling.abnormal": {
        "types": ["server.fan.fault", "server.thermal.high", "server.gpu.thermal.throttling", "server.thermal.state_event"],
        "name": "温度与散热保护异常",
        "description": "风扇故障、服务器温度过高或 GPU/NPU 热降频、热保护触发，可能导致算力下降、宕机或硬件损伤。",
        "discriminator": "统一以温度测点或散热部件为对象；需核对测点位置、温度趋势、风扇转速、液冷/风冷状态、进风温度、负载和降频原因。无论 CPU、GPU 还是整机温度，均按测点和保护动作归本族。",
        "confidence": "high",
    },
    "server.liquid.leakage": {
        "types": ["server.liquid.leakage"],
        "name": "服务器漏液",
        "description": "液冷系统漏液或漏液自检异常，存在短路和硬件损伤风险。",
        "discriminator": "以漏液测点/管路为对象；需核对测点位置、漏液量、自检结果、温控策略和现场处置记录。漏液是独立高风险本体，不与温度和风扇故障合并审核。",
        "confidence": "high",
    },
    "server.power_or_redundancy.abnormal": {
        "types": [
            "server.psu.fault", "server.power.voltage.abnormal", "server.power.current_probe.abnormal",
            "server.psu.powergood.abnormal", "server.psu.slot_loss", "server.redundancy.lost",
            "server.psu.warning", "server.psu.predictive_failure", "server.psu.state_event",
            "server.system.power_loss",
        ],
        "name": "供电与冗余异常",
        "description": "电源模块、电压/电流、PowerGood 信号、系统级掉电或供电冗余异常，可能导致宕机或失去故障容忍能力。",
        "discriminator": "以电源模块/供电路径/整机为对象；需核对 PSU 在位与输入输出、电压电流、PowerGood、机柜供电、掉电日志和管理操作。系统级掉电是结果入口，不默认等同 PSU 部件故障；warning 为风险态，predictive 为预测态，恢复/解除为 recovery 事件，不参与因果传播。",
        "confidence": "medium",
    },
    "server.storage.disk.fault_or_degrade": {
        "types": [
            "server.storage.disk.hw.fault", "server.storage.disk.predictive_failure",
            "server.storage.disk.smart.anomaly", "server.storage.disk.lifetime.high",
            "server.storage.disk.media_or_write.anomaly", "server.storage.disk.health.anomaly",
            "server.storage.disk.slot_loss", "server.storage.disk.state_event",
        ],
        "name": "物理盘故障或劣化",
        "description": "HDD/SSD/NVMe 硬件故障、SMART 异常、磨损或寿命风险，以及预测性故障。",
        "discriminator": "以物理盘/槽位为对象；需核对盘类型、SMART 指标、磨损度、介质错误、重映射和厂商预测模型。预测性故障是提前处置信号，不能等同已故障；故障解除或恢复正常是 recovery 事件，不参与因果传播。",
        "confidence": "medium",
    },
    "server.storage.disk.io_error": {
        "types": ["server.storage.disk.io_error"],
        "name": "物理盘 I/O 错误",
        "description": "块设备或系统日志出现 I/O 错误、介质错误或关键块错误，可能影响数据读写。",
        "discriminator": "以块设备/文件系统为对象；需核对错误计数、错误位置、设备状态、RAID 状态和业务读写影响。容量风险另归资源族。",
        "confidence": "medium",
    },
    "server.storage.raid.fault": {
        "types": [
            "server.storage.raid.controller.fault", "server.storage.raid.pd_state.abnormal",
            "server.storage.raid.bbu.abnormal",
        ],
        "name": "RAID 卡与阵列状态故障",
        "description": "RAID 控制器、物理盘/虚拟盘状态或 BBU/缓存电池异常，可能导致阵列降级或数据风险。",
        "discriminator": "以 RAID 控制器/阵列/物理盘为对象；需核对 PD/VD 状态、固件状态、BBU 电量和缓存策略。PD 状态变化需区分配置异常、降级和已失败。",
        "confidence": "medium",
    },
    "server.storage.enclosure.fault": {
        "types": ["server.storage.enclosure.fault"],
        "name": "存储扩展柜故障",
        "description": "磁盘扩展柜、背板或柜级部件故障，可能影响柜内多块磁盘。",
        "discriminator": "以扩展柜/背板为对象；需核对柜状态、关联槽位、电源和管理链路。与单盘故障分开。",
        "confidence": "medium",
    },
    "server.nic_link_or_optical.abnormal": {
        "types": [
            "server.nic.hw_or_link.fault", "server.nic.link.down", "server.nic.link.crc_error",
            "server.nic.link.signal_quality.abnormal", "server.nic.optical_module.fail",
            "server.nic.link.topology.abnormal", "server.nic.slot_loss", "server.nic.state_event",
        ],
        "name": "服务器网卡链路与光模块异常",
        "description": "网卡、端口、线缆、光模块或链路拓扑异常，可能影响服务器南北向流量。",
        "discriminator": "以网卡端口/线缆/光模块为对象；需核对链路状态、CRC/SNR、光模块 DOM、对端端口和拓扑认定。Down、质量劣化、光模块故障和拓扑异常分开判断。",
        "confidence": "medium",
    },
    "server.mainboard_or_bus.fault": {
        "types": [
            "server.mainboard.fault", "server.mainboard.pcie.fault", "server.mainboard.bus.fault",
            "server.mainboard_cmos.fault", "server.hardware_addr.fault", "server.cpu.machine_check",
            "server.hardware_addr.state_event", "server.mainboard.pcie.state_event",
        ],
        "name": "主板/总线故障与机器检查入口",
        "description": "主板、PCIe、系统总线、CMOS、硬件地址故障，或 MCE 机器检查入口。",
        "discriminator": "以主板部件/插槽/总线/MCE 事件为对象；需核对 PCIe 链路宽度与代际、总线错误、CMOS 状态、硬件地址记录和 MCE bank。MCE 常见指向 CPU/内存控制器，不暗示主板或总线故障；其归属待判，不预归 CPU。",
        "confidence": "medium",
    },
    "server.resource_capacity.risk": {
        "types": ["server.memory.capacity.high", "server.storage.disk.capacity.low"],
        "name": "服务器资源容量风险",
        "description": "内存资源超限或磁盘/文件系统可用空间不足，属于资源风险态，可能导致服务退化或写入失败。",
        "discriminator": "以资源水位为对象；需核对内存/磁盘水位、增长来源、进程/文件分布、清理策略和业务写入需求。容量风险不默认等同硬件故障。",
        "confidence": "medium",
    },
    "server.chassis_or_os.critical": {
        "types": ["server.chassis.critical.abnormal", "server.os.critical_stop", "server.system.hw_or_power.fault"],
        "name": "系统级结果与泛化入口",
        "description": "机箱 critical、OS critical stop、系统错误、未定硬件故障或电源轻微故障等泛化入口，需向具体部件或供电路径追溯。",
        "discriminator": "以整机/OS/系统级状态为对象；需核对关联部件告警、系统日志、崩溃记录、电源/温度状态和厂商 MIB。该族仅作审核入口，不能作为根因终态。",
        "confidence": "low",
    },
    "server.external_event.unclassified": {
        "types": ["server.external_event.unclassified"],
        "name": "外部事件未归类",
        "description": "当前仅有厂商 OID、临时通道、泛化故障或补充推送入口，需解析外部 syslog/trap 规则库后确定故障本体。",
        "discriminator": "以外部规则引用为对象；必须核对 OID、厂商 MIB、trap 变量和外部表达式，不根据厂商缩写猜测类型。",
        "confidence": "blocked",
    },
}


def main():
    summary_path = MODULE / "generated/review/server_type_summary.csv"
    output_path = MODULE / "generated/review/server_type_families.csv"
    with summary_path.open(encoding="utf-8", newline="") as input_file:
        rows = list(csv.DictReader(input_file))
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
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for order, (family_type, family) in enumerate(FAMILIES.items(), 1):
            members = [type_to_row[fault_type] for fault_type in family["types"]]
            writer.writerow({
                "domain": "server",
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
    print(f"服务器类型族 {len(FAMILIES)} 个写入 {output_path}")


if __name__ == "__main__":
    main()
