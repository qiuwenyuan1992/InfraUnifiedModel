#!/usr/bin/env python3
"""把标准规则目录导出为按域拆分的人工复核 CSV。"""

import csv
import json
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1]
FIELDS = [
    "record_uid",
    "domain",
    "channel",
    "source_category",
    "rule_name",
    "severity_source",
    "severity_normalized",
    "enabled",
    "trigger_signal",
    "external_rule_ref",
    "quality_flags",
    "source_updated_at",
    "source_created_at",
    "raw_ref",
]


def trigger_signal(record):
    signals = record["observed_features"]["signals"]
    if not signals:
        return ""
    return " ; ".join(
        f"{signal['path'] or '<missing path>'} {signal['operator'] or ''} {signal['value']}".strip()
        for signal in signals
    )


def main():
    source_path = MODULE / "generated/alert_rules.jsonl"
    rows = [json.loads(line) for line in source_path.read_text().splitlines()]
    output_dir = MODULE / "generated/review"
    output_dir.mkdir(parents=True, exist_ok=True)
    for domain in ("server", "network", "dci"):
        target = output_dir / f"{domain}_rules.csv"
        with target.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=FIELDS)
            writer.writeheader()
            for row in sorted(
                (row for row in rows if row["domain"] == domain),
                key=lambda row: (row["channel"], row["rule_name"], row["record_uid"]),
            ):
                writer.writerow(
                    {
                        "record_uid": row["record_uid"],
                        "domain": row["domain"],
                        "channel": row["channel"],
                        "source_category": row["source_category"],
                        "rule_name": row["rule_name"],
                        "severity_source": row["severity"]["source_value"],
                        "severity_normalized": row["severity"]["normalized"] or "",
                        "enabled": row["status"]["enabled"],
                        "trigger_signal": trigger_signal(row),
                        "external_rule_ref": row["external_rule_ref"] or "",
                        "quality_flags": "|".join(row["quality_flags"]),
                        "source_updated_at": row["source_updated_at"],
                        "source_created_at": row["source_created_at"] or "",
                        "raw_ref": row["raw_ref"],
                    }
                )
        print(f"导出 {domain}: {target}")


if __name__ == "__main__":
    main()
