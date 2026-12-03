#!/usr/bin/env python3
"""从跨域 fault_state 规范生成机器可读字典。"""

import csv
import json
import re
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]

STATES = [
    {
        "value": "fault",
        "name": "持续故障或功能失效",
        "is_fault_state": 1,
        "examples": ["端口 Down", "PDU 双路掉电", "物理盘故障", "链路中断"],
    },
    {
        "value": "degrade",
        "name": "质量、健康或性能劣化",
        "is_fault_state": 0,
        "examples": ["CRC", "误码率", "SNR", "光功率劣化", "SMART 异常"],
    },
    {
        "value": "risk",
        "name": "资源容量或运行风险",
        "is_fault_state": 0,
        "examples": ["CPU/内存过高", "会话表过高", "机柜电流超峰值", "磁盘剩余容量不足"],
    },
    {
        "value": "protective",
        "name": "系统主动触发的保护动作",
        "is_fault_state": 0,
        "examples": ["GPU 热降频", "波分保护倒换", "柴发启机", "UPS 电池放电"],
    },
    {
        "value": "predictive",
        "name": "预测模型提示即将故障",
        "is_fault_state": 0,
        "examples": ["磁盘预测性故障", "PSU 预测性故障"],
    },
    {
        "value": "recovery",
        "name": "恢复、解除、正常或 Up/Back 通知",
        "is_fault_state": 0,
        "examples": ["端口 Up", "PowerSupplyNormal", "FailureCleared", "InputBack"],
    },
]

MATCH_RULES = [
    {
        "state": "recovery",
        "match_keywords": ["normal", "deassert", "cleared", "恢复", "解除", "正常"],
        "event_code_keywords": ["up", "back", "normal"],
        "exclude_keywords": ["不可恢复", "永久性不可恢复", "permanent", "permanent failure", "abnormal"],
    },
    {
        "state": "protective",
        "match_keywords": ["启机", "倒换", "放电", "降频", "切换", "diesel start", "switchover", "discharge", "throttling"],
        "exclude_keywords": [
            "恢复", "解除", "deassert", "cleared", "abnormal", "fault", "failure",
            "切换故障", "切换失败", "切换异常", "倒换故障", "倒换失败", "倒换异常",
            "启机故障", "启机失败", "启机异常", "柴发启机失败",
            "放电故障", "放电失败", "放电异常", "降频故障", "降频失败", "降频异常",
        ],
    },
    {
        "state": "predictive",
        "match_keywords": ["predictive", "预测", "即将故障"],
        "exclude_keywords": ["cleared", "deassert", "解除", "恢复", "正常"],
    },
    {
        "state": "risk",
        "match_keywords": ["过高", "超限", "超电", "超峰值", "容量不足", "剩余容量", "high", "capacity", "exhausted"],
        "exclude_keywords": ["cleared", "deassert", "解除", "恢复", "正常"],
    },
    {
        "state": "degrade",
        "match_keywords": ["crc", "snr", "误码", "丢包", "延迟", "光功率", "温度异常", "湿度异常", "smart", "degrade", "劣化"],
        "exclude_keywords": ["cleared", "deassert", "解除", "恢复", "正常", "uncorrectable", "不可纠正"],
    },
    {
        "state": "fault",
        "match_keywords": ["down", "fail", "fault", "中断", "关机", "故障", "掉电", "不可纠正", "uncorrectable", "失败", "不可恢复", "interim recovery"],
        "event_code_keywords": ["abnormal"],
        "chinese_failure_keywords": ["异常"],
        "exclude_keywords": ["cleared", "deassert", "解除", "正常"],
        "protection_failure_groups": [
            ["启机", "失败"], ["启机", "故障"], ["启机", "异常"],
            ["倒换", "故障"], ["倒换", "失败"], ["倒换", "异常"],
            ["切换", "故障"], ["切换", "失败"], ["切换", "异常"],
            ["放电", "故障"], ["放电", "失败"], ["放电", "异常"],
            ["降频", "故障"], ["降频", "失败"], ["降频", "异常"],
        ],
    },
]

REGRESSION_CASES = [
    {"text": "PowerSupplyFailureCleared", "expected_state": "recovery"},
    {"text": "FaultDeassert", "expected_state": "recovery"},
    {"text": "【故障】设备主控板切换", "expected_state": "protective"},
    {"text": "波分倒换故障", "expected_state": "fault"},
    {"text": "波分倒换恢复", "expected_state": "recovery"},
    {"text": "柴发启机失败", "expected_state": "fault"},
    {"text": "柴发启机", "expected_state": "protective"},
    {"text": "MTLink 永久性不可恢复错误", "expected_state": "fault"},
    {"text": "VD_state=Interim Recovery", "expected_state": "fault"},
    {"text": "端口 Down", "expected_state": "fault"},
    {"text": "物理盘故障", "expected_state": "fault"},
    {"text": "链路中断", "expected_state": "fault"},
    {"text": "PowerSupplyFailure", "expected_state": "fault"},
    {"text": "PowerSupplyFault", "expected_state": "fault"},
    {"text": "InputBack", "expected_state": "recovery"},
    {"text": "PowerSupplyACBack", "expected_state": "recovery"},
    {"text": "LinkUp", "expected_state": "recovery"},
    {"text": "PortUp", "expected_state": "recovery"},
    {"text": "PowerSupplyAbnormal", "expected_state": "fault"},
    {"text": "switchover abnormal", "expected_state": "fault"},
    {"text": "UPS电池放电故障", "expected_state": "fault"},
    {"text": "UPS电池放电异常", "expected_state": "fault"},
    {"text": "GPU热降频失败", "expected_state": "fault"},
    {"text": "GPU热降频异常", "expected_state": "fault"},
]


def match_state(text, order):
    lowered = text.lower()
    tokens = [
        token.lower()
        for token in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[\u4e00-\u9fff]+", text)
    ]
    for state in order:
        if state is None:
            continue
        rule = next(item for item in MATCH_RULES if item["state"] == state)
        if any(keyword.lower() in lowered for keyword in rule.get("exclude_keywords", [])):
            continue
        required_groups = rule.get("protection_failure_groups", [])
        if required_groups and not any(
            all(keyword.lower() in lowered for keyword in group) for group in required_groups
        ):
            protective_rule = next(item for item in MATCH_RULES if item["state"] == "protective")
            protection_failed = any(
                keyword.lower() in lowered
                for keyword in protective_rule["exclude_keywords"]
                if keyword in ("abnormal", "fault", "failure")
            )
            if not protection_failed and any(keyword.lower() in lowered for keyword in protective_rule["match_keywords"]):
                continue
            required_groups = []
        if required_groups and not any(
            all(keyword.lower() in lowered for keyword in group) for group in required_groups
        ):
            continue
        matched = any(keyword.lower() in lowered for keyword in rule["match_keywords"])
        if not matched:
            matched = any(keyword in text for keyword in rule.get("chinese_failure_keywords", []))
        if not matched:
            matched = any(keyword.lower() in tokens for keyword in rule.get("event_code_keywords", []))
        if matched:
            return state
    return None


def example_regression_cases():
    return [
        {"text": example, "expected_state": state["value"]}
        for state in STATES
        for example in state["examples"]
    ]


def main():
    output_json = MODULE / "generated/fault_state_dictionary.json"
    output_csv = MODULE / "generated/review/fault_state_dictionary.csv"
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "schema_version": "baseokb.fault_state_dictionary.v1",
        "states": STATES,
        "unknown_state": {
            "value": None,
            "is_fault_state": 0,
            "rule": "状态无法判定时使用空值，不参与故障态聚合。",
        },
        "match_rules": MATCH_RULES,
        "regression_cases": REGRESSION_CASES + example_regression_cases(),
        "decision_order": [
            "protective", "recovery", "predictive", "risk", "degrade", "fault", None,
        ],
    }
    all_regression_cases = REGRESSION_CASES + example_regression_cases()
    for case in all_regression_cases:
        actual_state = match_state(case["text"], payload["decision_order"])
        if actual_state != case["expected_state"]:
            raise SystemExit(
                f"字典回归用例失败: {case['text']} expected={case['expected_state']} actual={actual_state}"
            )
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    fields = ["value", "name", "is_fault_state", "examples"]
    with output_csv.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for state in STATES:
            writer.writerow({
                "value": state["value"],
                "name": state["name"],
                "is_fault_state": state["is_fault_state"],
                "examples": "|".join(state["examples"]),
            })
        writer.writerow({
            "value": "",
            "name": "状态无法判定",
            "is_fault_state": 0,
            "examples": "厂商 OID|泛化入口",
        })
    print(f"fault_state 字典写入 {output_json} 与 {output_csv}")


if __name__ == "__main__":
    main()
