#!/usr/bin/env python3
"""生成 DCI 域第一轮人工审核类型族。"""

import csv
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]

FAMILIES = {
    "dci.power.mains_input.abnormal": {
        "types": [
            "dci.power.mains_input.voltage_abnormal",
            "dci.power.mains_input.supply_interrupt",
            "dci.power.transformer.supply_interrupt",
        ],
        "name": "市电与变压器供电异常",
        "description": "市电进线、变压器输入/输出、低压进线侧或列头柜市电输入出现电压异常、开关分闸或供电中断。",
        "discriminator": "以市电进线/变压器/列头柜输入为对象；需核对电压、电流、断路器、保护动作和上下游供电路径。",
        "confidence": "high",
    },
    "dci.power.ups.fault": {
        "types": [
            "dci.power.ups.input_interrupt", "dci.power.ups.output_interrupt",
            "dci.power.ups.supply_mode.abnormal", "dci.power.ups.output_frequency.abnormal",
        ],
        "name": "UPS 输入输出与运行异常",
        "description": "UPS 输入/输出中断、供电模式偏离预期或输出频率异常，影响 UPS 供电连续性。",
        "discriminator": "以 UPS 输入/输出/整机为对象；需核对输入输出电压电流、模式定义、旁路/电池状态和负载影响。",
        "confidence": "high",
    },
    "dci.power.ups.battery.abnormal": {
        "types": [
            "dci.power.ups.battery_switch.open", "dci.power.ups.battery_voltage.abnormal",
            "dci.power.ups.battery_soc.low", "dci.power.ups.battery_cell_temperature.abnormal",
            "dci.power.ups.battery_discharge",
        ],
        "name": "UPS 电池与放电状态",
        "description": "UPS 电池开关、电压、SOC、单体温度或电池放电状态异常，影响储能与兜底能力。",
        "discriminator": "以电池组/单体/开关为对象；需核对开关语义、电压、SOC、温度、放电电流、上游市电和放电时长。",
        "confidence": "medium",
    },
    "dci.power.diesel.abnormal": {
        "types": ["dci.power.diesel.start", "dci.power.diesel_fuel_level.abnormal"],
        "name": "柴发运行与燃料状态",
        "description": "柴发启机运行或日用油箱液位异常，影响后备电源能力。",
        "discriminator": "以柴发机组/日用油箱为对象；需核对运行状态、启机原因、负载、油位、水温和油压。",
        "confidence": "medium",
    },
    "dci.rack_pdu.power_loss": {
        "types": [
            "dci.rack_pdu.single_power_loss", "dci.rack_pdu.dual_power_loss",
            "dci.rack_pdu.zero_current",
        ],
        "name": "机柜 PDU 掉电与零电流",
        "description": "机柜 PDU 单路、双路掉电或长时间零电流，影响机柜供电或表示机柜无负载。",
        "discriminator": "以机柜/PDU 支路为对象；需核对 A/B 路电流、列头柜开关、资产状态、上下电记录和服务器双电源状态。",
        "confidence": "high",
    },
    "dci.power.rack_current.overload": {
        "types": ["dci.power.rack_current.overload"],
        "name": "机柜与列头柜过载风险",
        "description": "机柜、列头柜或机柜列电流超过业务或技术阈值，存在容量与跳闸风险。",
        "discriminator": "以机柜/列头柜/机柜列为对象；需核对相电流、峰值定义、负载增长、温升和配电容量。",
        "confidence": "high",
    },
    "dci.cooling.environment.abnormal": {
        "types": ["dci.cooling.cold_aisle.temperature.abnormal", "dci.cooling.cold_aisle.humidity.abnormal"],
        "name": "机房环境温湿度异常",
        "description": "冷通道温度或湿度偏离安全范围，IT 设备散热或静电/凝露风险升高。",
        "discriminator": "以冷通道/机房区域为对象；需核对温湿度测点、空调/冷机状态、气流组织和负载变化。",
        "confidence": "high",
    },
    "dci.cooling.chiller.abnormal": {
        "types": [
            "dci.cooling.chiller.shutdown", "dci.cooling.chiller.fault",
            "dci.cooling.chiller.load.high",
        ],
        "name": "冷机运行与故障",
        "description": "冷机关机、故障或负载过高，冷量供给能力下降。",
        "discriminator": "以冷机为对象；需核对运行状态、故障码、运行百分比、冷冻/冷却水温和冗余冷机。",
        "confidence": "medium",
    },
    "dci.cooling.water_pump.fault": {
        "types": ["dci.cooling.water_pump.fault"],
        "name": "冷冻/冷却水泵故障",
        "description": "冷冻水泵或冷却水泵故障，水循环能力下降或中断。",
        "discriminator": "以水泵为对象；需核对故障状态、运行电流、水流量、阀门、并联泵和冷机联锁。",
        "confidence": "high",
        "review_status": "inactive",
    },
    "dci.cooling.cooling_tower.fan.fault": {
        "types": ["dci.cooling.cooling_tower.fan.fault"],
        "name": "冷却塔风机故障",
        "description": "冷却塔风机故障，散热能力下降。",
        "discriminator": "以冷却塔风机为对象；需核对故障状态、运行电流、皮带/电机、水温和并联冷却塔。",
        "confidence": "high",
        "review_status": "inactive",
    },
    "dci.cooling.precision_ac.abnormal": {
        "types": ["dci.cooling.precision_ac.fan.fault", "dci.cooling.precision_ac.filter.blocked"],
        "name": "精密空调风机与滤网异常",
        "description": "精密空调内风机故障或滤网堵塞，送风能力和制冷效率下降。",
        "discriminator": "以精密空调风机/滤网为对象；需核对故障状态、送风量、风压、滤网压差、温湿度和并联冗余。",
        "confidence": "high",
        "review_status": "inactive",
    },
    "dci.liquid_cooling.cdu.abnormal": {
        "types": [
            "dci.liquid_cooling.cdu.supply_temperature.abnormal", "dci.liquid_cooling.cdu.leakage",
            "dci.liquid_cooling.cdu.pump.fault", "dci.liquid_cooling.cdu.power.abnormal",
            "dci.liquid_cooling.cdu.communication.abnormal", "dci.liquid_cooling.cdu.power_state.abnormal",
            "dci.liquid_cooling.cdu.filter.pressure_drop.abnormal",
        ],
        "name": "液冷 CDU 异常",
        "description": "液冷 CDU 供液温度、漏液、循环泵、供电、通讯、开关机或过滤器压差异常。",
        "discriminator": "以 CDU 回路/部件为对象；需核对温度、流量、压差、漏液测点、供电和通讯链路。供液温度是液冷环境容量风险，部件故障另行区分。",
        "confidence": "medium",
    },
}

REVIEW_STATUSES = {"active", "pending", "inactive", "blocked"}


def main():
    summary_path = MODULE / "generated/review/dci_type_summary.csv"
    output_path = MODULE / "generated/review/dci_type_families.csv"
    with summary_path.open(encoding="utf-8", newline="") as input_file:
        rows = list(csv.DictReader(input_file))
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
                "domain": "dci",
                "family_type": f"fam.{family_type}",
                "family_name": family["name"],
                "fault_description": family["description"],
                "discriminator": family["discriminator"],
                "rule_count": sum(int(row["rule_count"]) for row in members),
                "enabled_count": sum(int(row["enabled_count"]) for row in members),
                "max_severity_normalized": min(row["max_severity_normalized"] for row in members),
                "confidence": family["confidence"],
                "review_status": family.get("review_status", "active"),
                "fault_domain": "dci",
                "cross_domain_refs": "|".join(cross_refs),
                "cross_domain_rule_count": sum(
                    int(row.get("cross_domain_rule_count") or 0) for row in members
                ),
                "candidate_types": "|".join(family["types"]),
                "example_rules": " | ".join(row["example_rules"] for row in members[:3]),
                "review_order": order,
            })
    print(f"DCI 类型族 {len(FAMILIES)} 个写入 {output_path}")


if __name__ == "__main__":
    main()
