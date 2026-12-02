#!/usr/bin/env python3
"""dci adapter（机械版 v1）：74 条动环策略 → alert_mappings。

signature 源：strategyName（monitorCondition 全空，语义在策略名——2026-11-23 摸底定性）。
规则依据：故障字典-动环.md 观测面列（直接引用策略名原文）。

三桶 unmapped + excluded 同 netops 模式。硬约束：mapped 码必须 ∈ 动环字典表行。
用法：python3 dci_adapter.py
"""
import json
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
KG = os.path.dirname(HERE)
POOL = os.path.join(KG, "raw/dci/dci_strategies.json")
DICT_MD = os.path.join(KG, "故障字典-动环.md")
OUT = os.path.join(KG, "raw/dci/alert_mappings.json")

ADAPTER_VERSION = f"dci-mechanical-v1:{date.today().isoformat()}"

DICT = set(re.findall(r"^\|\s*`([a-z0-9_.]+)`", open(DICT_MD).read(), re.M))

# 规则按特异性降序；列头柜规则先于市电规则（"列头柜市电输入相电压异常"会被市电规则误吞）
RULES = [
    # 液冷 CDU 族（字典 §液冷）
    ("cdu-leak", r"CDU漏液", "power.cdu.leak"),
    ("cdu-temp-1st", r"一次侧供液温度", "power.cdu.supply_temp.abnormal_primary"),
    ("cdu-temp-2nd", r"二次侧供液温度", "power.cdu.supply_temp.abnormal_secondary"),
    ("cdu-pump", r"二次侧循环泵故障", "power.cdu.pump.fault_secondary"),
    ("cdu-power", r"CDU供电异常", "power.cdu.power.abnormal"),
    ("cdu-comm", r"CDU通讯异常", "power.cdu.comm.abnormal"),
    ("cdu-filter", r"CDU过滤器压差", "power.cdu.filter.differential"),
    # 列头柜族（先于市电族）
    ("busbar-overcurrent", r"列头柜主.{0,3}相超电", "power.rack.busbar.overcurrent"),
    ("busbar-voltage", r"列头柜市电输入相电压异常", "power.rack.busbar.voltage_abnormal"),
    ("busbar-input", r"列头柜市电输入中断", "power.rack.busbar.input_lost"),
    # 电力输入族
    ("mains-voltage", r"市电进线电压异常", "power.grid.mains.abnormal"),
    ("mains-breaker", r"市电(进线)?开关分闸", "power.grid.mains.breaker_open"),
    ("transformer-in", r"变压器输入供电中断", "power.grid.transformer.input_lost"),
    ("transformer-out", r"变压器输出低压进线柜供电中断", "power.grid.transformer.output_lost"),
    # UPS 族
    ("ups-in-lost", r"UPS输入相电压中断", "power.ups.input_lost"),
    ("ups-out-lost", r"UPS输出相电压中断", "power.ups.output_lost"),
    ("ups-in-zero", r"UPS输入电流为0", "power.ups.input_current_zero"),
    ("ups-out-zero", r"UPS输出电流为0", "power.ups.output_current_zero"),
    ("ups-mode", r"UPS供电模式异常", "power.ups.mode.abnormal"),
    ("ups-freq", r"UPS输出频率异常", "power.ups.frequency.abnormal"),
    # 电池族（开关分闸先于放电）
    ("batt-breaker", r"电池开关分闸", "power.battery.breaker_open"),
    ("batt-voltage", r"电池组电压(低|异常)", "power.battery.voltage_low"),
    ("batt-capacity", r"电池组剩余容量异常", "power.battery.capacity.abnormal"),
    ("batt-cell-temp", r"单体电池温度", "power.battery.cell.temp_high"),
    ("batt-discharge", r"电池放电", "power.battery.discharge"),
    # 柴发族
    ("genset-start", r"柴油发电机组启机|柴发启机", "power.genset.start"),
    ("genset-fuel", r"日用油箱液位异常", "power.genset.fuel_low"),
    # PDU 族（条数变体进实例属性）
    ("pdu-single", r"PDU单路掉电|机柜单路掉电", "power.rack.pdu.output_lost_single"),
    ("pdu-dual", r"PDU双路掉电", "power.rack.pdu.output_lost_dual"),
    # 机柜电流族（4/6/8 条、A/B/C 相、机房前缀均为实例变体）
    ("cab-over-tech", r"超技术峰值", "power.rack.cabinet.over_tech"),
    ("cab-over-biz", r"超业务峰值", "power.rack.cabinet.over_business"),
    ("cab-current-zero", r"机柜0电流", "power.rack.cabinet.current_zero"),
    ("row-overcurrent", r"机柜列超电", "power.row.overcurrent"),
    # 制冷族（阈值升序：35>30>27，长规则在前防误吞）
    ("temp-35", r"温度超35", "cooling.it_room.temp_critical"),
    ("temp-30", r"温度超30", "cooling.it_room.temp_high"),
    ("temp-27", r"温度超27", "cooling.it_room.temp_mid"),
    ("temp-low", r"温度低于\s?18", "cooling.it_room.temp_low"),
    ("hum-high", r"湿度超70", "cooling.it_room.humidity_high"),
    ("hum-low", r"湿度低于20", "cooling.it_room.humidity_low"),
    ("chiller-off", r"冷机关机", "cooling.chiller.off"),
    ("chiller-fault", r"冷机故障", "cooling.chiller.fault"),
    ("pump-chilled", r"冷冻水泵故障", "cooling.chilled_water.pump_fault"),
    ("pump-cooling", r"冷却水泵故障", "cooling.cooling_water.pump_fault"),
    ("tower-fan", r"冷却塔风机故障", "cooling.cooling_tower.fan_fault"),
    ("crac-fan", r"精密空调风机故障", "cooling.cr_ac.fan_fault"),
    ("crac-filter", r"精密空调滤网(堵塞|故障|脏堵)", "cooling.cr_ac.filter_dirty"),
]


def main():
    pool = json.load(open(POOL))
    mappings, buckets = [], {"parse_fail": [], "adapter_gap": [], "dict_gap": [], "excluded": []}
    for r in pool:
        name = (r.get("strategyName") or "").strip()
        if not name:
            buckets["parse_fail"].append({"strategy_id": r["id"], "reason": "空策略名"})
            continue
        hit = None
        for rid, pat, code in RULES:
            if re.search(pat, name):
                hit = (rid, code)
                break
        if hit:
            rid, code = hit
            if code not in DICT:
                print(f"[硬约束违规] 规则 {rid} 产出非字典码 {code}", file=sys.stderr)
                sys.exit(1)
            mappings.append({
                "strategy_id": r["id"], "signature": name,
                "stable_code": code, "rule_id": rid, "adapter_version": ADAPTER_VERSION,
            })
        else:
            # 未命中逐条定性（池小，硬编码三例；将来扩池后转规则表）
            if "CDU开关机" in name:
                buckets["dict_gap"].append({"strategy_id": r["id"], "signature": name,
                    "reason": "CDU 开关机事件语义待评审（动环字典 §六 待定项：暂不设码）——状态变化通知是否入码未裁"})
            elif "运行百分比" in name:
                buckets["dict_gap"].append({"strategy_id": r["id"], "signature": name,
                    "reason": "字典无冷机负载/百分比类码——压缩遗漏候选（真实缺口，非机械盲区）"})
            else:
                buckets["adapter_gap"].append({"strategy_id": r["id"], "signature": name,
                    "reason": "无机械规则命中（技术/业务峰值歧义等）"})

    out = {
        "adapter": "dci",
        "adapter_version": ADAPTER_VERSION,
        "source": "raw/dci/dci_strategies.json（74 条）",
        "dict_baseline": "故障字典-动环.md（52 码，2026-11-23 对账）",
        "counts": {
            "total": len(pool), "mapped": len(mappings),
            "parse_fail": len(buckets["parse_fail"]), "adapter_gap": len(buckets["adapter_gap"]),
            "dict_gap": len(buckets["dict_gap"]), "excluded": len(buckets["excluded"]),
        },
        "mappings": mappings,
        "unmapped": buckets,
    }
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    c = out["counts"]
    print(f"总 {c['total']}：mapped {c['mapped']} ({c['mapped']/c['total']:.0%}) | "
          f"parse_fail {c['parse_fail']} | adapter_gap {c['adapter_gap']} | "
          f"dict_gap {c['dict_gap']} | excluded {c['excluded']}")
    print(f"输出 → {OUT}")


if __name__ == "__main__":
    main()
