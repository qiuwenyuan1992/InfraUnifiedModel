#!/usr/bin/env python3
"""生成 DCI 告警规则到候选故障类型的行级草稿映射。"""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]

FAULT_TYPE_DRAFTS = {
    "dci.power.mains_input.voltage_abnormal": (
        "市电进线电压异常",
        "市电进线或列头柜市电输入相电压偏离正常范围，供电质量异常。",
        "以市电进线/列头柜输入为对象；需核对相电压、额定范围、负载和上游变压器输出。",
    ),
    "dci.power.mains_input.supply_interrupt": (
        "市电进线供电中断",
        "市电进线开关分闸或列头柜市电输入中断，市电供给中断。",
        "以市电进线/断路器/列头柜输入为对象；需核对断路器状态、进线电流、上游市电和柴发/UPS 动作。",
    ),
    "dci.power.transformer.supply_interrupt": (
        "变压器供电中断",
        "变压器输入、输出或低压进线侧供电中断，影响后级低压配电。",
        "以变压器及其馈线为对象；需核对高低压侧电压电流、保护动作、上游进线和下游列头柜状态。",
    ),
    "dci.power.ups.input_interrupt": (
        "UPS 输入供电中断",
        "UPS 主路输入电压或电流中断，UPS 可能转入电池或旁路供电。",
        "以 UPS 输入为对象；需核对输入电压/电流、旁路状态、电池状态、负载和柴发状态。",
    ),
    "dci.power.ups.output_interrupt": (
        "UPS 输出供电中断",
        "UPS 输出电压或电流中断，后级负载可能失电。",
        "以 UPS 输出为对象；需核对输出电压/电流、逆变/旁路状态、后级配电和负载状态。",
    ),
    "dci.power.ups.supply_mode.abnormal": (
        "UPS 供电模式异常",
        "UPS 运行模式偏离该机房或该设备的正常模式。",
        "以 UPS 为对象；需核对供电模式定义、输出状态、旁路/电池状态和上游输入状态，不按动作名判断状态。",
    ),
    "dci.power.ups.battery_switch.open": (
        "UPS 电池开关分闸",
        "UPS 电池开关状态偏离正常，电池回路可能退出或保护/故障分闸。",
        "以 UPS 电池开关为对象；需核对开关状态值定义、电池电流、UPS 供电模式、保护记录和厂商语义。",
    ),
    "dci.power.ups.battery_voltage.abnormal": (
        "UPS 电池电压异常",
        "UPS 电池组电压过高或过低，电池储能能力或充电状态异常。",
        "以电池组为对象；需核对电池总压、单体电压、充放电电流、SOC、温度和充电器状态。",
    ),
    "dci.power.ups.battery_soc.low": (
        "UPS 电池剩余容量异常",
        "UPS 电池组剩余容量低于阈值，续航能力下降。",
        "以电池组为对象；需核对 SOC、电池电压、放电电流、负载率和近期充放电记录。",
    ),
    "dci.power.ups.battery_cell_temperature.abnormal": (
        "UPS 单体电池温度异常",
        "单体电池温度超过阈值，存在电池劣化或热失控风险。",
        "以单体电池/电池架为对象；需核对单体温度、电压一致性、充放电电流、环境温度和电池健康记录。",
    ),
    "dci.power.ups.battery_discharge": (
        "UPS 电池放电",
        "UPS 电池进入放电工作状态，通常由市电异常或维护动作触发，为后级负载提供兜底供电。",
        "以 UPS 电池为对象；需核对电池工作状态、放电电流、剩余容量、市电输入、UPS 模式和放电时长。",
    ),
    "dci.power.ups.output_frequency.abnormal": (
        "UPS 输出频率异常",
        "UPS 输出频率偏离正常范围，可能影响对频率敏感的负载。",
        "以 UPS 输出为对象；需核对输出频率、逆变/旁路状态、负载类型和上游输入频率。",
    ),
    "dci.power.diesel.start": (
        "柴发启机",
        "柴油发电机组启动运行，为市电异常或演练提供后备供电。",
        "以柴发机组为对象；需核对机组运行状态、市电状态、柴发负载、油位、水温、油压和启动原因。",
    ),
    "dci.power.diesel_fuel_level.abnormal": (
        "柴发日用油箱液位异常",
        "柴发日用油箱液位过高或过低，影响柴发持续运行能力。",
        "以日用油箱为对象；需核对液位、油泵、供油阀、近期补油/耗油记录和柴发运行时长。",
    ),
    "dci.rack_pdu.single_power_loss": (
        "机柜 PDU 单路掉电",
        "机柜 PDU 一路电流为零，机柜失去一路供电，冗余能力下降。",
        "以机柜/PDU 支路为对象；需核对 A/B 路电流、对端列头柜开关、PDU 状态、服务器双电源状态和负载冗余。",
    ),
    "dci.rack_pdu.dual_power_loss": (
        "机柜 PDU 双路掉电",
        "机柜 PDU 两路电流同时为零，机柜负载可能整体失电。",
        "以机柜/PDU 支路为对象；需核对 A/B 路电流、列头柜开关、上游 UPS/配电、服务器状态和业务影响。",
    ),
    "dci.rack_pdu.zero_current": (
        "机柜长时间零电流",
        "机柜 PDU 连续长时间电流为零，可能是空柜、下电或采集异常。",
        "以机柜/PDU 支路为对象；需核对资产状态、上下电记录、A/B 路电流、采集通道和现场确认结果。",
    ),
    "dci.power.rack_current.overload": (
        "机柜或列头柜过载风险",
        "机柜、列头柜或机柜列电流超过业务/技术峰值，存在容量和跳闸风险。",
        "以机柜、列头柜或机柜列为对象；需核对电流、相别、业务/技术峰值、负载增长、温升和配电容量。",
    ),
    "dci.cooling.cold_aisle.temperature.abnormal": (
        "冷通道温度异常",
        "IT 房间冷通道温度过高、过低或达到高危阈值，IT 设备散热风险升高。",
        "以冷通道/机房区域为对象；需核对温度测点、空调/冷机状态、送回风温度、负载变化和气流组织。",
    ),
    "dci.cooling.cold_aisle.humidity.abnormal": (
        "冷通道湿度异常",
        "IT 房间冷通道湿度过高或过低，存在凝露、静电或设备腐蚀风险。",
        "以冷通道/机房区域为对象；需核对湿度测点、温度、加湿/除湿状态、空调运行和气流组织。",
    ),
    "dci.cooling.chiller.shutdown": (
        "冷机关机",
        "冷水机组运行百分比或系统运行状态为零，冷量供给中断或机组停止运行。",
        "以冷机为对象；需核对运行状态、故障码、启停记录、冷冻水温度、水泉状态和人工操作记录。",
    ),
    "dci.cooling.chiller.fault": (
        "冷机故障",
        "冷水机组系统故障状态触发，机组不能正常提供冷量。",
        "以冷机为对象；需核对系统故障状态、故障码、高压/低压、水温、水流、电源和复位记录。",
    ),
    "dci.cooling.chiller.load.high": (
        "冷机负载过高",
        "冷水机组运行百分比过高，制冷容量接近上限。",
        "以冷机为对象；需核对运行百分比、系统状态、冷冻/冷却水温度、负载变化和冗余冷机状态。",
    ),
    "dci.cooling.water_pump.fault": (
        "冷冻或冷却水泵故障",
        "冷冻水泵或冷却水泵故障状态触发，水循环能力下降或中断。",
        "以水泵为对象；需核对故障状态、运行电流、水流量、前后阀门、并联泵状态和冷机联锁。",
    ),
    "dci.cooling.cooling_tower.fan.fault": (
        "冷却塔风机故障",
        "冷却塔风机故障状态触发，散热能力下降。",
        "以冷却塔风机为对象；需核对风机故障状态、运行电流、皮带/电机、水温和并联冷却塔状态。",
    ),
    "dci.cooling.precision_ac.fan.fault": (
        "精密空调风机故障",
        "水冷或风冷精密空调内风机故障，空调送风能力下降。",
        "以精密空调为对象；需核对内风机故障、送风量、滤网、压缩机状态和并联冗余空调。",
    ),
    "dci.cooling.precision_ac.filter.blocked": (
        "精密空调滤网堵塞",
        "精密空调滤网堵塞，风阻升高，空调制冷和送风效率下降。",
        "以精密空调滤网为对象；需核对滤网状态、送风量、风压、温湿度和维护更换记录。",
    ),
    "dci.liquid_cooling.cdu.supply_temperature.abnormal": (
        "液冷供液温度异常",
        "液冷 CDU 一次侧或二次侧供液/回液温度异常，影响服务器液冷散热。",
        "以液冷 CDU 供液回路为对象；需核对一次/二次侧温度、流量、换热器、冷源状态和负载变化。",
    ),
    "dci.liquid_cooling.cdu.leakage": (
        "CDU 漏液",
        "液冷 CDU 漏水告警触发，存在液体泄漏和设备短路风险。",
        "以 CDU/漏液测点为对象；需核对漏液检测、管路压力、现场渗漏、阀门状态和应急处置记录。",
    ),
    "dci.liquid_cooling.cdu.pump.fault": (
        "液冷循环泵故障",
        "液冷二次侧循环泵失效，液冷流量或循环能力下降。",
        "以循环泵为对象；需核对泵故障状态、电流、流量、压差、阀门和冗余泵状态。",
    ),
    "dci.liquid_cooling.cdu.power.abnormal": (
        "CDU 供电异常",
        "液冷 CDU 异常掉电，CDU 功能可能中断。",
        "以 CDU 供电为对象；需核对掉电状态、供电回路、开关状态、UPS/PDU 供电路径和 CDU 运行状态。",
    ),
    "dci.liquid_cooling.cdu.communication.abnormal": (
        "CDU 通讯异常",
        "液冷 CDU 通讯状态异常，监控或控制链路不可用。",
        "以 CDU 通讯链路为对象；需核对通讯状态、网线/交换机、采集器、设备地址和本地显示状态。",
    ),
    "dci.liquid_cooling.cdu.power_state.abnormal": (
        "CDU 开关机状态异常",
        "液冷 CDU 开关机状态偏离正常开机状态。",
        "以 CDU 为对象；需核对开关机状态、运行状态、供电、启停记录和现场操作记录。",
    ),
    "dci.liquid_cooling.cdu.filter.pressure_drop.abnormal": (
        "CDU 过滤器压差异常",
        "液冷 CDU 一次侧或二次侧过滤器压差过高，滤网堵塞或流量阻力升高。",
        "以 CDU 过滤器为对象；需核对压差、流量、滤网状态、维护记录和并联回路状态。",
    ),
    "dci.external_event.unclassified": (
        "DCI 外部事件未归类",
        "当前规则名和触发条件不足以确定故障本体的 DCI 事件。",
        "以原始点表和厂商状态值为对象；必须核对点表、状态码、设备类型和外部规则说明，不根据通道名猜测。",
    ),
}


def signal_text(row):
    return "; ".join(
        f"{item['path'] or '<missing path>'} {item['operator'] or ''} {item['value']}".strip()
        for item in row["observed_features"]["signals"]
    )


def classify(row):
    name = row["rule_name"]
    if name.startswith("测试"):
        return "dci.external_event.unclassified", "test_rule", "test_rule", "test", None

    if name == "【电力】市电进线电压异常":
        return "dci.power.mains_input.voltage_abnormal", "voltage_abnormal", "", "production", "degrade"
    if name == "【电力】市电进线开关分闸":
        return "dci.power.mains_input.supply_interrupt", "input_breaker_open", "", "production", "fault"
    if "变压器输入供电中断" in name or "变压器输出低压进线柜供电中断" in name:
        return "dci.power.transformer.supply_interrupt", "transformer_supply_interrupt", "", "production", "fault"
    if "列头柜市电输入相电压异常" in name:
        return "dci.power.mains_input.voltage_abnormal", "mains_input_voltage_abnormal", "", "production", "degrade"
    if "列头柜市电输入中断" in name:
        return "dci.power.mains_input.supply_interrupt", "mains_input_interrupt", "", "production", "fault"
    if "UPS输入相电压中断" in name or "UPS输入电流为0" in name:
        return "dci.power.ups.input_interrupt", "ups_input_interrupt", "", "production", "fault"
    if "UPS输出相电压中断" in name or "UPS输出电流为0" in name:
        return "dci.power.ups.output_interrupt", "ups_output_interrupt", "", "production", "fault"
    if "UPS供电模式异常" in name:
        return "dci.power.ups.supply_mode.abnormal", "supply_mode_out_of_expected", "mode_code_semantics_pending", "production", None
    if "ups电池开关分闸" in name:
        return "dci.power.ups.battery_switch.open", "battery_breaker_open", "state_code_semantics_unknown", "production", None
    if "UPS电池组电压低" in name or "UPS电池组电压异常" in name:
        return "dci.power.ups.battery_voltage.abnormal", "battery_voltage_abnormal", "", "production", "degrade"
    if "UPS电池组剩余容量异常" in name:
        return "dci.power.ups.battery_soc.low", "battery_soc_abnormal", "", "production", "risk"
    if "单体电池温度异常" in name:
        return "dci.power.ups.battery_cell_temperature.abnormal", "battery_cell_temperature_abnormal", "", "production", "degrade"
    if "电池放电" in name:
        return "dci.power.ups.battery_discharge", "battery_discharge", "", "production", "protective"
    if "UPS输出频率异常" in name:
        return "dci.power.ups.output_frequency.abnormal", "output_frequency_abnormal", "", "production", "degrade"
    if "柴油发电机组启机" in name:
        if any(keyword in name for keyword in ("失败", "故障", "异常")):
            return "dci.power.diesel.start", "diesel_start_failed", "", "production", "fault"
        return "dci.power.diesel.start", "diesel_start", "", "production", "protective"
    if "柴发日用油箱液位异常" in name:
        return "dci.power.diesel_fuel_level.abnormal", "fuel_level_abnormal", "", "production", "risk"

    if "PDU单路掉电" in name or "机柜单路掉电" in name:
        return "dci.rack_pdu.single_power_loss", "single_power_loss", "", "production", "fault"
    if "PDU双路掉电" in name:
        return "dci.rack_pdu.dual_power_loss", "dual_power_loss", "", "production", "fault"
    if "连续48小时机柜0电流" in name:
        return "dci.rack_pdu.zero_current", "zero_current_48h", "empty_or_manual_shutdown_or_collection_abnormal", "production", None
    if "超业务峰值" in name:
        return "dci.power.rack_current.overload", "business_peak", "", "production", "risk"
    if any(keyword in name for keyword in ("超技术峰值", "超电", "超电告警")):
        return "dci.power.rack_current.overload", "technical_peak", "", "production", "risk"

    if "冷通道温度超" in name:
        return "dci.cooling.cold_aisle.temperature.abnormal", "cold_aisle_temperature_high", "", "production", "risk"
    if "冷通道温度低于" in name:
        return "dci.cooling.cold_aisle.temperature.abnormal", "cold_aisle_temperature_low", "", "production", "risk"
    if "冷通道湿度超" in name or "冷通道湿度低于" in name:
        return "dci.cooling.cold_aisle.humidity.abnormal", "cold_aisle_humidity_out_of_range", "", "production", "risk"
    if "冷机关机" in name:
        return "dci.cooling.chiller.shutdown", "chiller_shutdown", "shutdown_reason_pending", "production", None
    if "冷机故障" in name:
        return "dci.cooling.chiller.fault", "chiller_fault", "", "production", "fault"
    if "冷机运行百分比过高" in name:
        return "dci.cooling.chiller.load.high", "chiller_load_high", "", "production", "risk"
    if "冷冻水泵故障" in name or "冷却水泵故障" in name:
        return "dci.cooling.water_pump.fault", "water_pump_fault", "", "production", "fault"
    if "冷却塔风机故障" in name:
        return "dci.cooling.cooling_tower.fan.fault", "cooling_tower_fan_fault", "", "production", "fault"
    if "精密空调风机故障" in name:
        return "dci.cooling.precision_ac.fan.fault", "precision_ac_fan_fault", "", "production", "fault"
    if "精密空调滤网堵塞" in name:
        return "dci.cooling.precision_ac.filter.blocked", "filter_blocked", "", "production", "degrade"

    if "一次侧供液温度异常" in name or "二次侧供液温度异常" in name:
        return "dci.liquid_cooling.cdu.supply_temperature.abnormal", "liquid_supply_temperature_abnormal", "threshold_semantics_pending", "production", "degrade"
    if "CDU漏液" in name:
        return "dci.liquid_cooling.cdu.leakage", "cdu_leakage", "", "production", "fault"
    if "二次侧循环泵故障" in name:
        return "dci.liquid_cooling.cdu.pump.fault", "liquid_pump_fault", "", "production", "fault"
    if "CDU供电异常" in name:
        return "dci.liquid_cooling.cdu.power.abnormal", "cdu_power_abnormal", "", "production", "fault"
    if "CDU通讯异常" in name:
        return "dci.liquid_cooling.cdu.communication.abnormal", "cdu_communication_abnormal", "", "production", "fault"
    if "CDU开关机" in name:
        return "dci.liquid_cooling.cdu.power_state.abnormal", "cdu_power_state_abnormal", "shutdown_reason_pending", "production", None
    if "CDU过滤器压差异常" in name:
        return "dci.liquid_cooling.cdu.filter.pressure_drop.abnormal", "filter_pressure_drop_high", "", "production", "degrade"

    return "dci.external_event.unclassified", "", "unclassified", "production", None


def main():
    rows = [
        json.loads(line)
        for line in (MODULE / "generated/alert_rules.jsonl").read_text().splitlines()
        if json.loads(line)["domain"] == "dci"
    ]
    output_dir = MODULE / "generated/review"
    output_dir.mkdir(parents=True, exist_ok=True)
    detail_path = output_dir / "dci_rule_type_draft.csv"
    summary_path = output_dir / "dci_type_summary.csv"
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
            fault_type, subtype, ambiguity, scope, fault_state = classify(row)
            if scope == "test":
                continue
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
                "fault_domain": "dci",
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
        fault_type, subtype, ambiguity, scope, fault_state = classify(row)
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
            fault_state = sorted(state_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
            state_distribution = "|".join(
                f"{state or 'unresolved'}:{count}" for state, count in sorted(
                    state_counts.items(),
                    key=lambda item: (item[0] == "", item[0]),
                )
            )
            mixed = len(state_counts) > 1
            writer.writerow({
                "domain": "dci",
                "candidate_fault_type": fault_type,
                "rule_count": len(items),
                "enabled_count": sum(item[0]["status"]["enabled"] for item in items),
                "fault_type_name": FAULT_TYPE_DRAFTS[fault_type][0],
                "fault_description": FAULT_TYPE_DRAFTS[fault_type][1],
                "discriminator": FAULT_TYPE_DRAFTS[fault_type][2],
                "is_fault_state": "" if mixed else int((fault_state or "") == "fault"),
                "fault_rule_count": state_counts.get("fault", 0),
                "enabled_fault_rule_count": sum(
                    item[0]["status"]["enabled"] and item[3] == "fault" for item in items
                ),
                "fault_state": "" if mixed else fault_state,
                "state_is_mixed": int(mixed),
                "state_distribution": state_distribution,
                "state_distribution_in_domain": state_distribution,
                "cross_domain_state_distribution": "",
                "fault_domain": "dci",
                "cross_domain_refs": "",
                "cross_domain_rule_count": 0,
                "source_categories": "|".join(sorted({item[0]["source_category"] for item in items})),
                "max_severity_normalized": min(item[0]["severity"]["normalized"] or "P9" for item in items),
                "example_rules": " | ".join(item[0]["rule_name"] for item in items[:3]),
                "ambiguity_count": sum(bool(item[2]) for item in items),
            })
    print(f"DCI 生产规则草稿 {sum(classify(row)[3] == 'production' for row in rows)} 条写入 {detail_path}")
    print(f"DCI 候选类型统计 {len(grouped)} 个写入 {summary_path}")


if __name__ == "__main__":
    main()
