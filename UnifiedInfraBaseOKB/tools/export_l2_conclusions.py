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

def propagation_kind(source_domains, target_domains):
    if source_domains == target_domains:
        return "same_domain"
    if source_domains & target_domains:
        return "source_overlap"
    return "cross_domain"

def read_cross_domain_judgments():
    path = MODULE / "model/cross_domain_propagation_judgments.json"
    if not path.exists():
        return {}
    judgments = json.loads(path.read_text(encoding="utf-8"))["judgments"]
    return {item["relation_id"]: item for item in judgments}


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
    type_output = (CONCLUSION_DIR / "l2-types.csv").open("w", encoding="utf-8", newline="\n")
    writer = csv.DictWriter(type_output, fieldnames=type_fields, lineterminator="\n")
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
    type_output.close()

    domain_type_fields = [
        "l2_type", "l2_name", "domains", "candidate_fault_type", "candidate_fault_state",
        "domain_rule_count", "domain_enabled_count", "l2_rule_count", "l2_enabled_count",
        "semantic_role", "scenario_ids", "outgoing_relations", "evidence_basis",
        "incident_support_count",
    ]
    domain_rule_fields = [
        "record_uid", "source_rule_id", "rule_name", "channel", "enabled",
        "candidate_fault_type", "family_type", "fault_state", "l2_type", "l2_name",
        "semantic_role", "scenario_ids", "outgoing_relations", "evidence_basis",
        "incident_support_count", "raw_ref",
    ]
    for domain in ("server", "network", "dci"):
        domain_l2_types = {
            row["l2_type"] for row in mapping_rows
            if row["domain"] == domain and row["l2_decision"] == "map_to_l2"
        }
        domain_type_output = (CONCLUSION_DIR / f"{domain}-l2-types.csv").open("w", encoding="utf-8", newline="\n")
        writer = csv.DictWriter(domain_type_output, fieldnames=domain_type_fields, lineterminator="\n")
        writer.writeheader()
        for l2_type in sorted(domain_l2_types):
            type_row = next(row for row in types if row["l2_type"] == l2_type)
            candidates = mapping_by_l2[l2_type]
            for candidate in candidates:
                writer.writerow({
                    "l2_type": l2_type,
                    "l2_name": type_row["l2_name"],
                    "domains": type_row["domains"],
                    "candidate_fault_type": candidate["candidate_fault_type"],
                    "candidate_fault_state": candidate["candidate_fault_state"],
                    "domain_rule_count": candidate["rule_count"] if candidate["domain"] == domain else 0,
                    "domain_enabled_count": candidate["enabled_count"] if candidate["domain"] == domain else 0,
                    "l2_rule_count": type_row["rule_count"],
                    "l2_enabled_count": type_row["enabled_count"],
                    "semantic_role": coverage[l2_type]["semantic_role"],
                    "scenario_ids": "|".join(sorted(scenarios_by_type[l2_type])),
                    "outgoing_relations": outgoing_text(relations_by_from[l2_type]),
                    "evidence_basis": type_row["evidence_basis"],
                    "incident_support_count": type_row["incident_support_count"],
                })
        domain_type_output.close()

        domain_rule_output = (CONCLUSION_DIR / f"{domain}-alert-rules.csv").open("w", encoding="utf-8", newline="\n")
        writer = csv.DictWriter(domain_rule_output, fieldnames=domain_rule_fields, lineterminator="\n")
        writer.writeheader()
        for row in lineage_rows:
            if row["domain"] != domain:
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
        domain_rule_output.close()
        print(
            f"{domain} L2 types {len(domain_l2_types)} rows, "
            f"alert rules {sum(row['domain'] == domain for row in lineage_rows)} rows"
        )

    scenario_ref_path = MODULE / "model/scenario_relations.json"
    scenario_relation_rows = []
    if scenario_ref_path.exists():
        for ref in json.loads(scenario_ref_path.read_text(encoding="utf-8"))["relations"]:
            scenario_relation_rows.append((ref["scenario_id"], ref["relation_id"]))
    scenario_ids_by_relation = defaultdict(set)
    for scenario_id, relation_id in scenario_relation_rows:
        scenario_ids_by_relation[relation_id].add(scenario_id)

    type_domains = {
        row["l2_type"]: {item for item in row["domains"].split("|") if item}
        for row in types
    }
    type_domains["infra.observation.thermal_effect_pending"] = {"dci", "network", "server"}
    type_domains["infra.observation.visibility_loss"] = {"dci", "network", "server"}
    type_domains["infra.cooling.liquid_loop_degrade"] = {"dci"}
    cross_domain_judgments = read_cross_domain_judgments()
    cross_domain_fields = [
        "relation_id", "relation", "from_type", "from_name", "from_source_domains",
        "to_type", "to_name", "to_source_domains", "domain_path", "propagation_kind",
        "source_set_kind", "from_object_domain", "to_object_domain",
        "cross_domain_review_basis", "condition_ids", "scenario_ids", "evidence_basis",
        "incident_support_count",
    ]
    cross_domain_path = CONCLUSION_DIR / "cross-domain-propagation.csv"
    with cross_domain_path.open("w", encoding="utf-8", newline="\n") as output:
        writer = csv.DictWriter(output, fieldnames=cross_domain_fields, lineterminator="\n")
        writer.writeheader()
        cross_domain_rows = []
        for relation in relation_rows:
            source_domains = type_domains.get(relation["from"], set())
            target_domains = type_domains.get(relation["to"], set())
            source_set_kind = propagation_kind(source_domains, target_domains)
            if source_set_kind == "same_domain" and relation["id"] not in cross_domain_judgments:
                continue
            judgment = cross_domain_judgments.get(relation["id"])
            kind = judgment["propagation_kind"] if judgment else (
                "observation_annotation" if relation["to"] in {
                    "infra.observation.visibility_loss",
                    "infra.observation.thermal_effect_pending",
                } else source_set_kind
            )
            from_type_row = next((row for row in types if row["l2_type"] == relation["from"]), {})
            to_type_row = next((row for row in types if row["l2_type"] == relation["to"]), {})
            writer.writerow({
                "relation_id": relation["id"],
                "relation": relation["relation"],
                "from_type": relation["from"],
                "from_name": from_type_row.get("l2_name", ""),
                "from_source_domains": "|".join(sorted(source_domains)),
                "to_type": relation["to"],
                "to_name": to_type_row.get("l2_name", ""),
                "to_source_domains": "|".join(sorted(target_domains)),
                "domain_path": "|".join(sorted(source_domains)) + " -> " + "|".join(sorted(target_domains)),
                "propagation_kind": kind,
                "source_set_kind": source_set_kind,
                "from_object_domain": judgment["from_object_domain"] if judgment else "",
                "to_object_domain": judgment["to_object_domain"] if judgment else "",
                "cross_domain_review_basis": judgment["review_basis"] if judgment else "",
                "condition_ids": relation["conditions"],
                "scenario_ids": "|".join(sorted(scenario_ids_by_relation[relation["id"]])),
                "evidence_basis": relation["evidence_basis"],
                "incident_support_count": relation["incident_support_count"],
            })
            cross_domain_rows.append(kind)
        print(
            "Cross-domain propagation "
            f"{len(cross_domain_rows)} rows -> {cross_domain_path}; "
            + "; ".join(
                f"{kind}={cross_domain_rows.count(kind)}"
                for kind in dict.fromkeys(cross_domain_rows)
            )
        )

    print(f"L2 conclusion types {len(types)} rows -> {CONCLUSION_DIR / 'l2-types.csv'}")


if __name__ == "__main__":
    main()
