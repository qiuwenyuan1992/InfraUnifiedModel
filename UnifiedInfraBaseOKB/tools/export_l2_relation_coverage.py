#!/usr/bin/env python3
"""Export L2 type relation coverage for type-graph review."""

import csv
import json
from collections import defaultdict
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]
REVIEW_DIR = MODULE / "generated/review"
MODEL_DIR = MODULE / "model"

def main():
    with (REVIEW_DIR / "l2_type_draft.csv").open(encoding="utf-8") as source:
        types = list(csv.DictReader(source))
    relations = json.loads((MODEL_DIR / "l2_relations.json").read_text(encoding="utf-8"))["relations"]

    trigger_in = defaultdict(list)
    trigger_out = defaultdict(list)
    annotation_in = defaultdict(list)
    annotation_out = defaultdict(list)
    for relation in relations:
        endpoint_pairs = (
            (trigger_in if relation["relation"] == "trigger" else annotation_in, relation["to"], relation["id"]),
            (trigger_out if relation["relation"] == "trigger" else annotation_out, relation["from"], relation["id"]),
        )
        for direction, endpoint, relation_id in endpoint_pairs:
            direction[endpoint].append(relation_id)

    rows = []
    for type_row in types:
        l2_type = type_row["l2_type"]
        has_trigger_in = bool(trigger_in[l2_type])
        has_trigger_out = bool(trigger_out[l2_type])
        # 容量/资源压力类天然多因、少直接下游，孤立不视为硬缺口。
        pressure_or_degrade_only = (
            l2_type.endswith("_pressure")
            or l2_type in {
                "infra.power.facility_supply_degrade",
                "infra.power.ups_output_quality_degrade",
            }
        )
        intentional_terminal_type = l2_type in {
            "infra.compute.cmos_failure",
            "infra.compute.cpu_failure",
            "infra.network.clock_failure",
            "infra.network.multicast_service_failure",
        }
        if has_trigger_in and has_trigger_out:
            role = "intermediate"
        elif has_trigger_in:
            role = "terminal"
        elif has_trigger_out:
            role = "root"
        elif annotation_in[l2_type] or annotation_out[l2_type]:
            role = "risk_only"
        else:
            if intentional_terminal_type:
                role = "isolated_by_design"
            else:
                role = "isolated_by_design" if pressure_or_degrade_only else "isolated"
        rows.append(
            {
                "l2_type": l2_type,
                "l2_name": type_row["l2_name"],
                "semantic_role": role,
                "existing_trigger_in": "|".join(sorted(trigger_in[l2_type])),
                "existing_trigger_out": "|".join(sorted(trigger_out[l2_type])),
                "existing_annotation_in": "|".join(sorted(annotation_in[l2_type])),
                "existing_annotation_out": "|".join(sorted(annotation_out[l2_type])),
                "isolated_reason": (
                    "intentional_terminal_type_pending_gap" if intentional_terminal_type
                    else "pressure_or_quality_degrade_requires_context" if role == "isolated_by_design"
                    else "no_current_relation" if role == "isolated"
                    else ""
                ),
                "knowledge_gap": "manual_review_required" if role == "isolated" else "",
                "evidence_required": "direct_causality_review" if role in {"root", "intermediate", "terminal"} else "object_and_isolation_review",
            }
        )

    output_path = REVIEW_DIR / "l2_type_relation_coverage.csv"
    fields = [
        "l2_type", "l2_name", "semantic_role", "existing_trigger_in", "existing_trigger_out",
        "existing_annotation_in", "existing_annotation_out", "isolated_reason",
        "knowledge_gap", "evidence_required",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"L2 relation coverage {len(rows)} rows -> {output_path}")

if __name__ == "__main__":
    main()
