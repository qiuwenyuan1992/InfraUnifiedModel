#!/usr/bin/env python3
"""把 BaseOKB 直连抓取的三源策略清洗成标准观测规则目录。"""

import argparse
import hashlib
import json
import os
import hashlib
from collections import Counter
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile


MODULE = Path(__file__).resolve().parents[1]
LEVELS = {
    "cloudbee": {"S1": "P0", "S2": "P1", "S3": "P2", "S4": "P3"},
    "netops": {"A1": "P0", "A3": "P1", "A5": "P2", "A7": "P3", "A9": "P4"},
    "dci": {"L1": "P0", "L2": "P1", "L3": "P2", "L4": "P3"},
}
SOURCE_DOMAINS = {"cloudbee": "server", "netops": "network", "dci": "dci"}

CLOUDBEE_CHANNELS = {
    "server_agent_disk": "agent_metric",
    "server_agent_gpu": "agent_metric",
    "server_agent_mec": "agent_metric",
    "server_agent_network": "agent_metric",
    "server_agent_raid": "agent_metric",
    "server_agent_syslog": "syslog",
    "server_bmc_syslog": "bmc_syslog",
    "server_ccae_syslog": "syslog",
    "server_forecast_alarm": "forecast",
    "server_gpu_exporter": "exporter",
    "server_ipmi_syslog": "ipmi_syslog",
    "server_loss_syslog": "loss_detection",
    "server_optical_modules": "optical_module",
    "server_snmp_syslog": "snmptrap",
}
NETOPS_CHANNELS = {
    "burst_traffic": "metric",
    "concurrency": "metric",
    "cpu_usage": "metric",
    "crc": "metric",
    "ib_alarm": "system_event",
    "memory_usage": "metric",
    "nq_finance": "metric",
    "ping": "probe",
    "pkg_monitor": "metric",
    "port_drop": "metric",
    "port_queue_drop": "metric",
    "session": "metric",
    "syslog": "syslog",
    "telemetry_normal": "telemetry",
    "traffic_dci": "metric",
    "traffic_export": "metric",
    "traffic_finance": "metric",
    "traffic_port": "metric",
    "traffic_port_group_queue": "metric",
    "traffic_port_group_sum": "metric",
    "vpn": "system_event",
    "wdm_syslog": "syslog",
}


def condition(analysis_rule, prefix, condition_key):
    return {
        "expressions": analysis_rule.get(f"{prefix}_expressions"),
        "point_list": analysis_rule.get(f"{prefix}_point_list"),
        "logic": analysis_rule.get(f"{prefix}_logic"),
        "condition_list": analysis_rule.get(condition_key),
        "type": analysis_rule.get(f"{prefix}_type"),
        "period": analysis_rule.get(f"{prefix}_period"),
        "touch_count": analysis_rule.get(f"{prefix}_touch_count"),
        "period_continue": analysis_rule.get(f"{prefix}_period_continue"),
    }


def signals_from(trigger):
    signals = []
    for entry in trigger["expressions"] or []:
        if any(entry.get(key) not in (None, "") for key in ("path", "op", "value")):
            signals.append(
                {
                    "field": "alarm_expressions",
                    "path": entry.get("path") or None,
                    "operator": entry.get("op") or None,
                    "value": entry.get("value"),
                }
            )
    for entry in trigger["point_list"] or []:
        if entry.get("point"):
            signals.append(
                {
                    "field": "alarm_point_list",
                    "path": entry["point"],
                    "operator": entry.get("op") or None,
                    "value": entry.get("value"),
                }
            )
    return signals


def normalize(row, source, batch_meta):
    analysis_rule = row["analysisRule"]
    monitor_object = row.get("monitorObject") or {}
    trigger = condition(analysis_rule, "alarm", "trigger_condition_list")
    signals = signals_from(trigger)
    external_rule = monitor_object.get("syslog_rule") or None
    category = row["category"]
    channels = {
        "cloudbee": CLOUDBEE_CHANNELS,
        "netops": NETOPS_CHANNELS,
        "dci": {"dci_normal": "dci_point"},
    }
    level_token = row["levelName"].split("-")[0]
    unknown_level = row["levelName"] == "-"
    return {
        "schema_version": "baseokb.alert_rule.v1",
        "source_system": source,
        "domain": SOURCE_DOMAINS[source],
        "source_category": category,
        "channel": channels[source][category],
        "source_rule_id": row["id"],
        "source_basic_id": row.get("basicId"),
        "record_uid": f"{source}:{row['id']}",
        "rule_name": row["strategyName"],
        "trigger_condition": trigger,
        "recovery_condition": condition(analysis_rule, "recover", "recover_condition_list"),
        "external_rule_ref": external_rule,
        "severity": {
            "source_value": row["levelName"],
            "normalized": None if unknown_level else LEVELS[source][level_token],
        },
        "observed_features": {
            "signals": signals,
            "fault_type": (monitor_object.get("fault_type") or {}).get("value"),
            "fault_part": (monitor_object.get("fault_parts") or {}).get("value"),
            "device_types": monitor_object.get("device_type") or [],
        },
        "status": {
            "source_value": row["status"],
            "enabled": row["status"] == 1,
        },
        "source_updated_at": row["updatedAt"],
        "source_created_at": row.get("createdAt"),
        "quality_flags": quality_flags(category, signals, external_rule, unknown_level),
        "raw_ref": f"generated/raw/{batch_meta['file']}#id={row['id']}",
        "snapshot_fetched_at": batch_meta["fetched_at"],
        "snapshot_api": batch_meta["api"],
        "snapshot_sha256": batch_meta["snapshot_sha256"],
    }


def quality_flags(category, signals, external_rule, unknown_level):
    flags = []
    if not signals:
        flags.append("condition_in_external_rule" if external_rule else "condition_unavailable")
    if category in ("server_agent_syslog", "server_bmc_syslog", "server_ccae_syslog", "server_ipmi_syslog", "server_snmp_syslog") and not external_rule:
        flags.append("missing_external_rule_ref")
    if unknown_level:
        flags.append("unknown_severity")
    return flags


def validate_row(row, source):
    required = ("id", "strategyName", "levelName", "status", "updatedAt", "analysisRule", "category")
    missing = [key for key in required if key not in row]
    if missing:
        raise ValueError(f"{source} 策略缺少字段 {missing}: {row}")
    if not isinstance(row["analysisRule"], dict):
        raise ValueError(f"{source} 策略 analysisRule 不是对象: {row['id']}")
    if row["levelName"] != "-" and LEVELS[source].get(row["levelName"].split("-")[0]) is None:
        raise ValueError(f"{source} 策略等级未定义: {row['id']} {row['levelName']}")
    if row["status"] not in (0, 1):
        raise ValueError(f"{source} 策略 status 非预期: {row['id']} {row['status']}")


def summarize(records):
    by_source = Counter(record["source_system"] for record in records)
    by_domain = Counter(record["domain"] for record in records)
    by_channel = Counter(record["channel"] for record in records)
    by_quality = Counter(flag for record in records for flag in record["quality_flags"])
    enabled = Counter((record["source_system"], record["status"]["enabled"]) for record in records)
    return {
        "schema_version": "baseokb.alert_rule.v1",
        "total": len(records),
        "by_source": dict(sorted(by_source.items())),
        "by_domain": dict(sorted(by_domain.items())),
        "by_channel": dict(sorted(by_channel.items())),
        "enabled": {str(source): {"true": enabled[(source, True)], "false": enabled[(source, False)]} for source in sorted(by_source)},
        "quality_flags": dict(sorted(by_quality.items())),
    }


def external_rule_report(records):
    grouped = {}
    for record in records:
        ref = record["external_rule_ref"]
        if not ref:
            continue
        grouped.setdefault(ref, []).append(record)
    rows = []
    for ref, rules in sorted(grouped.items(), key=lambda item: (item[1][0]["source_system"], item[0])):
        first = rules[0]
        rows.append(
            {
                "external_rule_ref": ref,
                "source_system": first["source_system"],
                "source_category": first["source_category"],
                "channel": first["channel"],
                "source_rule_count": len(rules),
                "source_rule_ids": [rule["source_rule_id"] for rule in rules],
                "rule_names": sorted({rule["rule_name"] for rule in rules}),
            }
        )
    return {
        "unique_external_rules": len(rows),
        "source_rules_with_external_ref": sum(row["source_rule_count"] for row in rows),
        "by_source": dict(Counter(row["source_system"] for row in rows)),
        "rules": rows,
    }


def content_hash(record):
    stable = {key: value for key, value in record.items() if key not in ("raw_ref", "snapshot_fetched_at", "snapshot_api", "snapshot_sha256")}
    canonical = json.dumps(stable, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, default=MODULE / "generated/raw")
    parser.add_argument("--output-dir", type=Path, default=MODULE / "generated")
    args = parser.parse_args()

    meta_path = args.raw_dir / "fetch_meta.json"
    if not meta_path.exists():
        raise SystemExit(f"缺少抓取批次登记 {meta_path}，先运行 fetch_alert_rules.py")
    batches = {batch["source_system"]: batch for batch in json.loads(meta_path.read_text())}
    if set(batches) != set(SOURCE_DOMAINS):
        raise SystemExit(f"抓取批次不完整，当前来源: {sorted(batches)}")

    records = []
    seen = set()
    for source in sorted(SOURCE_DOMAINS):
        batch_meta = batches[source]
        snapshot_path = args.raw_dir / batch_meta["file"]
        snapshot_bytes = snapshot_path.read_bytes()
        batch_meta = dict(batch_meta, snapshot_sha256=hashlib.sha256(snapshot_bytes).hexdigest())
        rows = json.loads(snapshot_bytes)
        if len(rows) != batch_meta["total_fetched"]:
            raise ValueError(f"{source} 批次行数与登记不一致")
        for row in rows:
            validate_row(row, source)
            key = (source, row["id"])
            if key in seen:
                raise ValueError(f"策略身份重复 {key}")
            seen.add(key)
            record = normalize(row, source, batch_meta)
            record["content_hash"] = content_hash(record)
            records.append(record)

    report = summarize(records)
    external_rules = external_rule_report(records)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in (
        ("alert_rules.jsonl", records),
        ("alert_rules_summary.json", report),
        ("external_rule_refs.json", external_rules),
    ):
        target = args.output_dir / name
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output_dir, delete=False) as temporary:
            temporary_path = Path(temporary.name)
        try:
            with temporary_path.open("w", encoding="utf-8") as output:
                if isinstance(payload, list):
                    for record in payload:
                        output.write(json.dumps(record, ensure_ascii=False) + "\n")
                else:
                    output.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            os.replace(temporary_path, target)
        finally:
            temporary_path.unlink(missing_ok=True)
    print(f"{len(records)} 条标准观测规则已写入 {args.output_dir / 'alert_rules.jsonl'}")
    print(f"质量摘要已写入 {args.output_dir / 'alert_rules_summary.json'}")


if __name__ == "__main__":
    main()
