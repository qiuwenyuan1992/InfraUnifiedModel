#!/usr/bin/env python3
"""生成三域 provisional observation 审核投影和成员清单。"""

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]


def load_mapping():
    mapping_path = MODULE / "generated/review/cross_domain_type_mapping.csv"
    mappings = {}
    with mapping_path.open(encoding="utf-8", newline="") as mapping_file:
        for row in csv.DictReader(mapping_file):
            for domain, column in (
                ("server", "server_types"),
                ("network", "network_types"),
                ("dci", "dci_types"),
            ):
                for candidate_type in row[column].split("|"):
                    if candidate_type:
                        mappings[candidate_type] = row
    return mappings


def metric_paths(signal):
    path = signal.get("path")
    if isinstance(path, list):
        return path
    if path is None:
        return []
    return [path]


def is_simple_metric_path(path):
    expression_markers = (
        "(", "offset", " by ", " and ", " or ", "{", "}", " != ", " == "
    )
    if any(marker in path for marker in expression_markers):
        return False
    return bool(path)


def canonical_signals(signals):
    raw_metric_paths = []
    selected_signals = []
    paths = set()
    for signal in signals:
        signal_paths = metric_paths(signal)
        if not signal_paths or signal_paths == ["<missing path>"]:
            continue
        raw_metric_paths.extend(signal_paths)
        if signal_paths == ["$.raid_tools"] or signal_paths == ["$.increase_errors"]:
            continue
        if signal_paths == ["$.raid_card. cache"]:
            continue
        if len(signal_paths) != 1 or not is_simple_metric_path(signal_paths[0]):
            continue
        paths.add(signal_paths[0])
        selected_signals.append(signal)
    if len(paths) != 1:
        return None, raw_metric_paths
    return selected_signals, raw_metric_paths


def normalize_parts(candidate_type, subtype, rule_name, signals):
    name = rule_name.lower()
    object_role = "unspecified"
    metric_key = "unspecified"
    selected_signals, raw_metric_paths = canonical_signals(signals)
    metric_key_source = "unspecified"
    normalization_status = "unspecified"
    if selected_signals is not None:
        metric_key = metric_paths(selected_signals[0])[0]
        metric_key_source = "structured_signal_path"
        normalization_status = "metric_normalized"
    fallback_metric_key = None
    if candidate_type in ("net.line.packet_loss.high", "net.line.latency.high"):
        object_role = "line"
        fallback_metric_key = "packet_loss" if "丢包" in rule_name else "latency"
    elif candidate_type in ("net.device.cpu.high", "net.device.memory.high"):
        object_role = "network_device"
        fallback_metric_key = (
            "cpu" if candidate_type.endswith("cpu.high") else "memory"
        )
    elif candidate_type in ("server.power.voltage.abnormal", "server.psu.powergood.abnormal"):
        object_role = "server_power_path"
        fallback_metric_key = (
            "voltage" if candidate_type.endswith("voltage.abnormal") else "powergood"
        )
    elif candidate_type in ("server.psu.fault", "net.device.psu.fault"):
        object_role = "psu_module"
        fallback_metric_key = "psu_state"
    elif candidate_type == "server.nic.link.down":
        object_role = "server_nic_link"
        fallback_metric_key = "link_state"
    elif candidate_type == "net.port.down":
        object_role = "switch_port_link"
        fallback_metric_key = "link_state"
    elif candidate_type == "net.line.reachability.fail":
        object_role = "line_channel"
        fallback_metric_key = "reachability"
    elif candidate_type == "net.reachability.probe.fail":
        object_role = "network_device"
        fallback_metric_key = "reachability"
    if metric_key == "unspecified" and fallback_metric_key is not None:
        metric_key = fallback_metric_key
        metric_key_source = "candidate_type_mapping"
        normalization_status = "candidate_mapping"
    clear_words = re.findall(
        r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[a-z]+(?<!\d)|[\u4e00-\u9fff]+", rule_name
    )
    clear_tokens = {word.lower() for word in clear_words}
    if any(
        exception in rule_name
        for exception in ("不可恢复", "永久性不可恢复", "Interim Recovery", "正常值为")
    ):
        event_direction = "assert"
    elif (
        any(word in clear_tokens for word in ("up", "back", "normal"))
        or "ok" in name
    ) and "abnormal" not in clear_tokens:
        event_direction = "clear"
    elif any(word in name for word in ("deassert", "cleared", "解除")):
        event_direction = "clear"
    elif any(word in name for word in ("down", "fail", "fault", "中断", "故障", "失败", "掉电")):
        event_direction = "assert"
    else:
        event_direction = "unspecified"
    return (
        object_role,
        metric_key,
        event_direction,
        raw_metric_paths,
        metric_key_source,
        normalization_status,
    )


def comparison_direction(rule_name, signals):
    if "低于" in rule_name or "小于" in rule_name:
        return "below"
    if "超" in rule_name or "大于" in rule_name or "高于" in rule_name:
        return "above"
    operators = [
        signal.get("operator") for signal in signals if signal.get("operator")
    ]
    comparison_operators = {
        operator for operator in operators if operator in (">", ">=", "<", "<=")
    }
    if {">", ">="}.intersection(comparison_operators) and {"<", "<="}.intersection(comparison_operators):
        return "out_of_range"
    if not operators:
        return "unspecified"
    first_operator = operators[0]
    if first_operator in (">", ">="):
        return "above"
    if first_operator in ("<", "<="):
        return "below"
    if first_operator in ("!=", "=="):
        return "state_change"
    return "unspecified"


def main():
    review_dir = MODULE / "generated/review"
    l0_review_dir = review_dir / "l0_observation"
    l0_review_dir.mkdir(parents=True, exist_ok=True)
    mappings = load_mapping()
    groups = defaultdict(list)
    members = []
    source_rules = {}
    source_path = MODULE / "generated/alert_rules.jsonl"
    for line in source_path.read_text().splitlines():
        source_row = json.loads(line)
        source_rules[source_row["record_uid"]] = source_row
    for domain in ("server", "network", "dci"):
        draft_path = review_dir / f"{domain}_rule_type_draft.csv"
        with draft_path.open(encoding="utf-8", newline="") as draft_file:
            for row in csv.DictReader(draft_file):
                candidate_type = row["candidate_fault_type"]
                mapping = mappings.get(candidate_type)
                unified_type = mapping["unified_type"] if mapping else candidate_type
                relation = mapping["relation"] if mapping else "unmapped"
                object_role_hint = row["source_category"] or "unspecified"
                event_or_metric_hint = row["subtype"] or "unspecified"
                source_row = source_rules[row["record_uid"]]
                signals = source_row["observed_features"]["signals"]
                normalized_parts = normalize_parts(
                    candidate_type, row["subtype"], row["rule_name"], signals
                )
                object_role, metric_key, event_direction, raw_metric_paths, metric_key_source, normalization_status = normalized_parts
                if metric_key_source == "structured_signal_path":
                    direction_signals = [signal for signal in signals if metric_key in metric_paths(signal)]
                else:
                    direction_signals = signals
                direction = comparison_direction(row["rule_name"], direction_signals)
                fault_state = row["fault_state"] or "null"
                provisional_key = (domain, unified_type, object_role, metric_key, event_direction, direction, fault_state)
                provisional_key_text = "|".join(provisional_key)
                groups[provisional_key].append(row)
                members.append({
                    "record_uid": row["record_uid"],
                    "raw_ref": row["raw_ref"],
                    "domain": domain,
                    "channel": row["channel"],
                    "source_candidate_type": candidate_type,
                    "unified_type": unified_type,
                    "relation": relation,
                    "object_role": object_role,
                    "metric_key": metric_key,
                    "event_direction": event_direction,
                    "comparison_direction": direction,
                    "fault_state": fault_state,
                    "raw_metric_paths": "|".join(raw_metric_paths),
                    "metric_key_source": metric_key_source,
                    "normalization_status": normalization_status,
                    "provisional_key": provisional_key_text,
                    "ambiguity": row["ambiguity"] or "",
                    "gap_hint": "dict_gap" if relation == "pending_external_rules" else "",
                    "normalization_pending": int(
                        object_role == "unspecified"
                        or metric_key == "unspecified"
                        or event_direction == "unspecified"
                        or direction == "unspecified"
                    ),
                    "review_flag": int(
                        bool(row["ambiguity"])
                        or object_role == "unspecified"
                        or metric_key == "unspecified"
                        or event_direction == "unspecified"
                        or direction == "unspecified"
                    ),
                })

    output_path = l0_review_dir / "provisional_observation_projection.csv"
    fields = [
        "domain", "unified_type", "object_role", "metric_key", "event_direction",
        "comparison_direction",
        "fault_state", "rule_count", "enabled_count", "example_rules",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for key, rows in sorted(groups.items()):
            domain, unified_type, object_role, metric_key, event_direction, direction, fault_state = key
            writer.writerow({
                "domain": domain,
                "unified_type": unified_type,
                "object_role": object_role,
                "metric_key": metric_key,
                "event_direction": event_direction,
                "comparison_direction": direction,
                "fault_state": fault_state,
                "rule_count": len(rows),
                "enabled_count": sum(row["enabled"] == "True" for row in rows),
                "example_rules": " | ".join(row["rule_name"] for row in rows[:3]),
            })
    print(f"provisional observation 投影 {len(groups)} 组写入 {output_path}")

    members_path = l0_review_dir / "provisional_observation_members.csv"
    member_fields = [
        "record_uid", "raw_ref", "domain", "channel", "source_candidate_type",
        "unified_type", "relation", "object_role", "metric_key", "event_direction",
        "comparison_direction", "fault_state", "raw_metric_paths", "metric_key_source",
        "normalization_status", "provisional_key", "ambiguity", "gap_hint",
        "normalization_pending", "review_flag",
    ]
    with members_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=member_fields)
        writer.writeheader()
        writer.writerows(members)
    print(f"provisional observation 成员 {len(members)} 条写入 {members_path}")


if __name__ == "__main__":
    main()
