#!/usr/bin/env python3
"""Export current L2 conclusion projections for human review."""

import csv
import json
from collections import defaultdict
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]
REVIEW_DIR = MODULE / "generated/review"
CONCLUSION_DIR = MODULE / "conclusions"


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def outgoing_text(relations):
    return "|".join(
        ":".join([
            relation["id"],
            relation["relation"],
            relation["to"],
            ",".join(relation.get("conditions", {})) or "none",
        ])
        for relation in relations
    )


def main():
    types = read_csv(REVIEW_DIR / "l2_type_draft.csv")
    mapping_rows = read_csv(REVIEW_DIR / "l2_candidate_mapping_draft.csv")
    coverage = {row["l2_type"]: row for row in read_csv(REVIEW_DIR / "l2_type_relation_coverage.csv")}
    lineage_rows = read_csv(REVIEW_DIR / "l2_alert_lineage.csv")
    relation_rows = read_csv(REVIEW_DIR / "l2_relations.csv") if (REVIEW_DIR / "l2_relations.csv").exists() else []
    if not relation_rows:
        relation_rows = []
        for relation in json.loads((MODULE / "model/l2_relations.json").read_text(encoding="utf-8"))["relations"]:
            item = dict(relation)
            item["conditions"] = "|".join(relation.get("conditions", {}))
            relation_rows.append(item)

    scenarios_by_type = defaultdict(set)
    for row in lineage_rows:
        if row["scenario_ids"]:
            scenarios_by_type[row["l2_type"]].update(row["scenario_ids"].split("|"))

    relations_by_from = defaultdict(list)
    for relation in relation_rows:
        relation = dict(relation)
        relation["conditions"] = relation["conditions"].split("|") if relation["conditions"] else []
        relations_by_from[relation["from"]].append(relation)

    mapping_by_l2 = defaultdict(list)
    for row in mapping_rows:
        if row["l2_decision"] == "map_to_l2":
            mapping_by_l2[row["l2_type"]].append(row)

    CONCLUSION_DIR.mkdir(parents=True, exist_ok=True)

    type_fields = [
        "l2_type", "l2_name", "origin", "domains", "candidate_types",
        "candidate_count", "rule_count", "enabled_count", "semantic_role",
        "scenario_ids", "outgoing_relations", "evidence_basis", "incident_support_count",
    ]
    with (CONCLUSION_DIR / "l2-types.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=type_fields)
        writer.writeheader()
        for type_row in types:
            l2_type = type_row["l2_type"]
            writer.writerow({
                "l2_type": l2_type,
                "l2_name": type_row["l2_name"],
                "origin": "inferred" if type_row["evidence_basis"] == "expert_hypothesis" else "alert_rules",
                "domains": type_row["domains"],
                "candidate_types": type_row["candidate_types"],
                "candidate_count": type_row["candidate_count"],
                "rule_count": type_row["rule_count"],
                "enabled_count": type_row["enabled_count"],
                "semantic_role": coverage[l2_type]["semantic_role"],
                "scenario_ids": "|".join(sorted(scenarios_by_type[l2_type])),
                "outgoing_relations": outgoing_text(relations_by_from[l2_type]),
                "evidence_basis": type_row["evidence_basis"],
                "incident_support_count": type_row["incident_support_count"],
            })

    network_candidates = {
        row["candidate_fault_type"] for row in mapping_rows
        if row["domain"] == "network" and row["l2_decision"] == "map_to_l2"
    }
    network_l2_types = {
        row["l2_type"] for row in mapping_rows
        if row["domain"] == "network" and row["l2_decision"] == "map_to_l2"
    }

    network_type_fields = [
        "l2_type", "l2_name", "domains", "candidate_fault_type", "candidate_fault_state",
        "network_rule_count", "network_enabled_count", "l2_rule_count", "l2_enabled_count",
        "semantic_role", "scenario_ids", "outgoing_relations", "evidence_basis",
        "incident_support_count",
    ]
    with (CONCLUSION_DIR / "network-l2-types.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=network_type_fields)
        writer.writeheader()
        for l2_type in sorted(network_l2_types):
            type_row = next(row for row in types if row["l2_type"] == l2_type)
            candidates = mapping_by_l2[l2_type]
            for candidate in candidates:
                writer.writerow({
                    "l2_type": l2_type,
                    "l2_name": type_row["l2_name"],
                    "domains": type_row["domains"],
                    "candidate_fault_type": candidate["candidate_fault_type"],
                    "candidate_fault_state": candidate["candidate_fault_state"],
                    "network_rule_count": candidate["rule_count"] if candidate["domain"] == "network" else 0,
                    "network_enabled_count": candidate["enabled_count"] if candidate["domain"] == "network" else 0,
                    "l2_rule_count": type_row["rule_count"],
                    "l2_enabled_count": type_row["enabled_count"],
                    "semantic_role": coverage[l2_type]["semantic_role"],
                    "scenario_ids": "|".join(sorted(scenarios_by_type[l2_type])),
                    "outgoing_relations": outgoing_text(relations_by_from[l2_type]),
                    "evidence_basis": type_row["evidence_basis"],
                    "incident_support_count": type_row["incident_support_count"],
                })

    network_rule_fields = [
        "record_uid", "source_rule_id", "rule_name", "channel", "enabled",
        "candidate_fault_type", "family_type", "fault_state", "l2_type", "l2_name",
        "semantic_role", "scenario_ids", "outgoing_relations", "evidence_basis",
        "incident_support_count", "raw_ref",
    ]
    with (CONCLUSION_DIR / "network-alert-rules.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=network_rule_fields)
        writer.writeheader()
        for row in lineage_rows:
            if row["domain"] != "network":
                continue
            l2_type = row["l2_type"]
            writer.writerow({
                "record_uid": row["record_uid"],
                "source_rule_id": row["source_rule_id"],
                "rule_name": row["rule_name"],
                "channel": row["channel"],
                "enabled": row["enabled"],
                "candidate_fault_type": row["candidate_fault_type"],
                "family_type": row["family_type"],
                "fault_state": next(
                    candidate["candidate_fault_state"] for candidate in mapping_by_l2[l2_type]
                    if candidate["candidate_fault_type"] == row["candidate_fault_type"]
                ),
                "l2_type": l2_type,
                "l2_name": row["l2_name"],
                "semantic_role": row["semantic_role"],
                "scenario_ids": row["scenario_ids"],
                "outgoing_relations": outgoing_text(relations_by_from[l2_type]),
                "evidence_basis": row["evidence_basis"],
                "incident_support_count": row["incident_support_count"],
                "raw_ref": row["raw_ref"],
            })

    print(f"L2 conclusion types {len(types)} rows -> {CONCLUSION_DIR / 'l2-types.csv'}")
    print(f"Network L2 types {len(network_l2_types)} rows -> {CONCLUSION_DIR / 'network-l2-types.csv'}")
    print(f"Network alert rules {sum(row['domain'] == 'network' for row in lineage_rows)} rows -> {CONCLUSION_DIR / 'network-alert-rules.csv'}")


if __name__ == "__main__":
    main()
