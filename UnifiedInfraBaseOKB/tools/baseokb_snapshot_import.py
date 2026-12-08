#!/usr/bin/env python3
"""Freeze BaseOKB data into a snapshot and import it into independent MySQL."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parents[1]
REVIEW_DIR = MODULE_DIR / "generated/review"
MODEL_DIR = MODULE_DIR / "model"
SNAPSHOT_ROOT = MODULE_DIR / "snapshots"
IMPORTER_VERSION = "baseokb-importer-v1"
MODEL_VERSION = "l2_draft_v0.1"
DEFAULT_CONTAINER = "mysql_docker-mysql_1"
DEFAULT_DATABASE = "baseokb"
DEFAULT_DSN = "root:@tcp(127.0.0.1:3306)/baseokb"
SNAPSHOT_MANIFEST_HASH = "901301b42ad63c54cff7d844fd8462fbb0a7eb16a536908d3e694433f5450e88"

CSV_FILES = [
    "l2_type_draft.csv",
    "l2_alert_lineage.csv",
    "l2_candidate_mapping_draft.csv",
    "server_type_families.csv",
    "network_type_families.csv",
    "dci_type_families.csv",
]

MODEL_FILES = [
    "conditions.json",
    "scenarios.json",
    "l2_relations.json",
    "scenario_relations.json",
    "cross_domain_propagation_judgments.json",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_dsn(dsn: str) -> tuple[str, str, str]:
    if "@tcp(" not in dsn:
        raise ValueError("DSN must look like user:password@tcp(host:port)/database")
    credentials, _ = dsn.split("@tcp(", 1)
    username, password = credentials.split(":", 1)
    return username, password, dsn.rsplit("/", 1)[-1]


def mysql(container: str, database: str, sql: str, username: str, password: str) -> str:
    result = subprocess.run(
        ["podman", "exec", "-i", container, "mysql", "--default-character-set=utf8mb4", f"-u{username}", f"-p{password}"],
        input=f"USE `{database}`;\n{sql}", text=True, capture_output=True, check=False,
    )
    errors = [line for line in result.stderr.splitlines() if "Using a password" not in line]
    if result.returncode:
        raise RuntimeError("\n".join(errors).strip())
    return result.stdout


def quote(value: object | None) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    return "'" + text.replace("\\", "\\\\").replace("'", "''").replace("\r", "\\r").replace("\n", "\\n") + "'"


def create_snapshot(snapshot_id: str) -> Path:
    snapshot_dir = SNAPSHOT_ROOT / snapshot_id
    if snapshot_dir.exists():
        raise RuntimeError(f"snapshot already exists: {snapshot_dir}")
    data_dir = snapshot_dir / "data"
    data_dir.mkdir(parents=True)

    manifest = {
        "snapshot_id": snapshot_id,
        "model_version": MODEL_VERSION,
        "importer_version": IMPORTER_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": [],
        "counts": {},
    }

    for name in CSV_FILES:
        source = REVIEW_DIR / name
        rows = load_csv(source)
        shutil.copy2(source, data_dir / name)
        manifest["files"].append({
            "name": name,
            "kind": "csv",
            "sha256": sha256(source),
            "row_count": len(rows),
        })
        manifest["counts"][name] = len(rows)

    parsed_models = {}
    for name in MODEL_FILES:
        source = MODEL_DIR / name
        parsed_models[name] = load_json(source)
        shutil.copy2(source, data_dir / name)
        root_key = next(key for key, value in parsed_models[name].items() if isinstance(value, list))
        manifest["files"].append({
            "name": name,
            "kind": "json",
            "sha256": sha256(source),
            "row_count": len(parsed_models[name][root_key]),
        })
        manifest["counts"][name] = len(parsed_models[name][root_key])

    source_manifest = "\n".join(
        f"{row['sha256']}  {row['name']}" for row in manifest["files"]
    )
    manifest["source_manifest_hash"] = hashlib.sha256(source_manifest.encode("utf-8")).hexdigest()
    (snapshot_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return snapshot_dir


def validate_snapshot(snapshot_dir: Path) -> dict:
    manifest = load_json(snapshot_dir / "manifest.json")
    errors: list[str] = []
    files: dict[str, Path] = {}
    for row in manifest["files"]:
        path = snapshot_dir / "data" / row["name"]
        if not path.exists():
            errors.append(f"missing file: {row['name']}")
            continue
        if sha256(path) != row["sha256"]:
            errors.append(f"hash mismatch: {row['name']}")
        files[row["name"]] = path
        if row["kind"] == "csv" and len(load_csv(path)) != row["row_count"]:
            errors.append(f"row count mismatch: {row['name']}")

    if errors:
        raise RuntimeError("snapshot validation failed:\n" + "\n".join(errors))

    types = load_csv(files["l2_type_draft.csv"])
    types.extend([
        {
            "l2_type": "infra.observation.visibility_loss",
            "l2_name": "观测可见性丢失",
            "status": "draft",
            "evidence_basis": "expert_hypothesis",
            "incident_support_count": "0",
            "candidate_count": "0",
            "rule_count": "0",
            "enabled_count": "0",
            "domains": "dci|network|server",
            "candidate_types": "",
            "candidate_fault_state_distribution": "",
        },
        {
            "l2_type": "infra.observation.thermal_effect_pending",
            "l2_name": "热影响待判定",
            "status": "draft",
            "evidence_basis": "expert_hypothesis",
            "incident_support_count": "0",
            "candidate_count": "0",
            "rule_count": "0",
            "enabled_count": "0",
            "domains": "dci|network|server",
            "candidate_types": "",
            "candidate_fault_state_distribution": "",
        },
    ])
    rules = load_csv(files["l2_alert_lineage.csv"])
    mappings = load_csv(files["l2_candidate_mapping_draft.csv"])
    families = (
        load_csv(files["server_type_families.csv"])
        + load_csv(files["network_type_families.csv"])
        + load_csv(files["dci_type_families.csv"])
    )
    conditions = load_json(files["conditions.json"])["conditions"]
    scenarios = load_json(files["scenarios.json"])["scenarios"]
    relations = load_json(files["l2_relations.json"])["relations"]
    scenario_relations = load_json(files["scenario_relations.json"])["relations"]
    judgments = load_json(files["cross_domain_propagation_judgments.json"])["judgments"]

    type_ids = {row["l2_type"] for row in types}
    family_ids = {row["family_type"] for row in families}
    candidate_ids = {row["candidate_fault_type"] for row in mappings}
    condition_ids = {row["condition_id"] for row in conditions}
    scenario_ids = {row["scenario_id"] for row in scenarios}
    relation_ids = {row["id"] for row in relations}

    for row in rules:
        if row["l2_type"] not in type_ids:
            errors.append(f"rule {row['record_uid']} references missing l2_type {row['l2_type']}")
        if row["family_type"] not in family_ids:
            errors.append(f"rule {row['record_uid']} references missing family {row['family_type']}")
        if row["candidate_fault_type"] not in candidate_ids:
            errors.append(f"rule {row['record_uid']} references missing candidate {row['candidate_fault_type']}")

    for row in mappings:
        if row["l2_type"] and row["l2_type"] not in type_ids:
            errors.append(f"candidate {row['candidate_fault_type']} references missing l2_type {row['l2_type']}")
        if row["family_type"] not in family_ids:
            errors.append(f"candidate {row['candidate_fault_type']} references missing family {row['family_type']}")

    for row in relations:
        if row["from"] not in type_ids:
            errors.append(f"relation {row['id']} references missing from type {row['from']}")
        if row["to"] not in type_ids:
            errors.append(f"relation {row['id']} references missing to type {row['to']}")
        for condition_id in row.get("conditions", {}):
            if condition_id not in condition_ids:
                errors.append(f"relation {row['id']} references missing condition {condition_id}")

    for row in scenario_relations:
        if row["scenario_id"] not in scenario_ids:
            errors.append(f"scenario relation references missing scenario {row['scenario_id']}")
        if row["relation_id"] not in relation_ids:
            errors.append(f"scenario relation references missing relation {row['relation_id']}")

    for row in judgments:
        if row["relation_id"] not in relation_ids:
            errors.append(f"judgment references missing relation {row['relation_id']}")

    for scenario in scenarios:
        for l2_type in scenario["involved_types"]:
            if l2_type not in type_ids:
                errors.append(f"scenario {scenario['scenario_id']} references missing type {l2_type}")

    rule_counts = Counter(row["l2_type"] for row in rules)
    for row in types:
        if int(row["rule_count"]) != rule_counts[row["l2_type"]]:
            errors.append(f"rule count mismatch for {row['l2_type']}")

    duplicate_errors = []
    for name, key in [
        ("l2_type_draft.csv", "l2_type"),
        ("l2_alert_lineage.csv", "record_uid"),
        ("l2_candidate_mapping_draft.csv", "candidate_fault_type"),
    ]:
        rows = load_csv(files[name])
        duplicates = [item for item, count in Counter(row[key] for row in rows).items() if count > 1]
        if duplicates:
            duplicate_errors.append(f"{name}: {duplicates}")
    if duplicate_errors:
        errors.extend(duplicate_errors)

    if errors:
        raise RuntimeError("cross-file validation failed:\n" + "\n".join(errors))

    return {
        "manifest": manifest,
        "types": types,
        "rules": rules,
        "mappings": mappings,
        "families": families,
        "conditions": conditions,
        "scenarios": scenarios,
        "relations": relations,
        "scenario_relations": scenario_relations,
        "judgments": judgments,
    }


def insert_sql(table: str, columns: list[str], rows: list[dict]) -> str:
    if not rows:
        return ""
    chunk_size = 200
    statements = []
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start:start + chunk_size]
        values = []
        for row in chunk:
            values.append("(" + ",".join(quote(row.get(column)) for column in columns) + ")")
        statements.append(f"INSERT INTO `{table}` ({','.join(columns)}) VALUES\n{','.join(values)};\n")
    return "".join(statements)


def snapshot_record(
    container: str,
    database: str,
    snapshot_id: str,
    username: str,
    password: str,
) -> tuple[str, str] | None:
    output = mysql(
        container,
        database,
        f"SELECT status, source_manifest_hash FROM baseokb_import_snapshots WHERE snapshot_id={quote(snapshot_id)};",
        username,
        password,
    )
    rows = [line.split("\t") for line in output.splitlines() if line and line != "status\tsource_manifest_hash"]
    return (rows[0][0], rows[0][1]) if rows else None


def import_snapshot(container: str, database: str, snapshot_id: str, username: str, password: str) -> bool:
    snapshot_dir = SNAPSHOT_ROOT / snapshot_id
    data = validate_snapshot(snapshot_dir)
    manifest = data["manifest"]
    record = snapshot_record(container, database, snapshot_id, username, password)
    if record is not None:
        status, source_manifest_hash = record
        if source_manifest_hash != SNAPSHOT_MANIFEST_HASH or manifest["source_manifest_hash"] != SNAPSHOT_MANIFEST_HASH:
            raise RuntimeError(f"snapshot manifest hash mismatch for {snapshot_id}")
        if status == "imported":
            print("snapshot already imported")
            return True
        raise RuntimeError(f"snapshot status is {status}, cannot import")

    statements = [
        "START TRANSACTION;",
        "INSERT IGNORE INTO baseokb_model_versions(model_version, description) VALUES ({}, 'BaseOKB L2 draft baseline');".format(quote(MODEL_VERSION)),
        "INSERT INTO baseokb_import_snapshots(snapshot_id, model_version, source_manifest_hash, status, importer_version) VALUES ({},{},{},'importing',{});".format(quote(snapshot_id), quote(MODEL_VERSION), quote(SNAPSHOT_MANIFEST_HASH), quote(IMPORTER_VERSION)),
    ]

    statements.append(insert_sql("baseokb_import_files", ["snapshot_id", "file_name", "sha256", "row_count"], [
        {"snapshot_id": snapshot_id, "file_name": row["name"], "sha256": row["sha256"], "row_count": row["row_count"]}
        for row in manifest["files"]
    ]))

    type_rows = [{"snapshot_id": snapshot_id, **row} for row in data["types"]]
    statements.append(insert_sql("baseokb_l2_types", [
        "snapshot_id", "l2_type", "l2_name", "status", "evidence_basis", "incident_support_count",
        "candidate_count", "rule_count", "enabled_count", "domains", "candidate_types", "candidate_fault_state_distribution",
    ], type_rows))

    candidate_rows = [{"snapshot_id": snapshot_id, **row} for row in data["mappings"]]
    statements.append(insert_sql("baseokb_candidates", [
        "snapshot_id", "domain", "candidate_fault_type", "family_type", "candidate_fault_state",
        "rule_count", "enabled_count", "l2_decision", "l2_type", "hold_reason", "status",
    ], candidate_rows))

    family_rows = []
    family_candidate_rows = []
    for row in data["families"]:
        family_rows.append({"snapshot_id": snapshot_id, **row})
        for candidate in row["candidate_types"].split("|"):
            if candidate:
                family_candidate_rows.append({
                    "snapshot_id": snapshot_id,
                    "family_type": row["family_type"],
                    "candidate_fault_type": candidate,
                })
    statements.append(insert_sql("baseokb_families", [
        "snapshot_id", "domain", "family_type", "family_name", "fault_description", "discriminator",
        "rule_count", "enabled_count", "max_severity_normalized", "confidence", "review_status",
        "review_order", "fault_domain", "cross_domain_refs", "cross_domain_rule_count",
        "candidate_types", "example_rules",
    ], family_rows))
    statements.append(insert_sql("baseokb_family_candidates", [
        "snapshot_id", "family_type", "candidate_fault_type",
    ], family_candidate_rows))

    rule_rows = [
        {**row, "snapshot_id": snapshot_id, "enabled": row["enabled"] == "True"}
        for row in data["rules"]
    ]
    statements.append(insert_sql("baseokb_alert_rules", [
        "snapshot_id", "record_uid", "source_rule_id", "rule_name", "domain", "channel", "enabled",
        "candidate_fault_type", "family_type", "l2_type", "semantic_role", "scenario_ids",
        "relation_ids", "relation_conditions", "evidence_basis", "incident_support_count", "raw_ref",
    ], rule_rows))

    condition_rows = [{
        "snapshot_id": snapshot_id,
        "condition_key": row["condition_id"],
        "condition_type": row["condition_type"],
        "evidence_required": "|".join(row.get("evidence_required", [])),
        "evaluation_mode": row["evaluation_mode"],
        "default_evaluation": row["default_evaluation"],
    } for row in data["conditions"]]
    statements.append(insert_sql("baseokb_conditions", [
        "snapshot_id", "condition_key", "condition_type", "evidence_required", "evaluation_mode", "default_evaluation",
    ], condition_rows))

    relation_rows = []
    relation_condition_rows = []
    for row in data["relations"]:
        relation_rows.append({
            "snapshot_id": snapshot_id,
            "relation_id": row["id"],
            "relation_type": row["relation"],
            "from_type": row["from"],
            "to_type": row["to"],
            "traversable": row["traversable"],
            "evidence_basis": row["evidence_basis"],
            "incident_support_count": row["incident_support_count"],
        })
        for condition_id, expected in row.get("conditions", {}).items():
            relation_condition_rows.append({
                "snapshot_id": snapshot_id,
                "relation_id": row["id"],
                "condition_key": condition_id,
                "expected_result": json.dumps(expected, ensure_ascii=False, separators=(",", ":")),
            })
    statements.append(insert_sql("baseokb_relations", [
        "snapshot_id", "relation_id", "relation_type", "from_type", "to_type", "traversable",
        "evidence_basis", "incident_support_count",
    ], relation_rows))
    statements.append(insert_sql("baseokb_relation_conditions", [
        "snapshot_id", "relation_id", "condition_key", "expected_result",
    ], relation_condition_rows))

    scenario_rows = []
    scenario_type_rows = []
    for row in data["scenarios"]:
        scenario_rows.append({
            "snapshot_id": snapshot_id,
            "scenario_id": row["scenario_id"],
            "name": row["name"],
            "description": row["description"],
        })
        for l2_type in row["involved_types"]:
            scenario_type_rows.append({
                "snapshot_id": snapshot_id,
                "scenario_id": row["scenario_id"],
                "l2_type": l2_type,
            })
    statements.append(insert_sql("baseokb_scenarios", [
        "snapshot_id", "scenario_id", "name", "description",
    ], scenario_rows))
    statements.append(insert_sql("baseokb_scenario_types", [
        "snapshot_id", "scenario_id", "l2_type",
    ], scenario_type_rows))
    statements.append(insert_sql("baseokb_scenario_relations", [
        "snapshot_id", "scenario_id", "relation_id",
    ], [{"snapshot_id": snapshot_id, **row} for row in data["scenario_relations"]]))

    statements.append(insert_sql("baseokb_cross_domain_judgments", [
        "snapshot_id", "relation_id", "propagation_kind", "from_object_domain", "to_object_domain",
        "scope_judgment", "review_basis",
    ], [{"snapshot_id": snapshot_id, **row} for row in data["judgments"]]))

    statements.append("UPDATE baseokb_import_snapshots SET status='imported', imported_at=NOW() WHERE snapshot_id={};".format(quote(snapshot_id)))
    statements.append("COMMIT;")
    mysql(container, database, "\n".join(statements), username, password)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--container", default=os.getenv("BASEOKB_MYSQL_CONTAINER", DEFAULT_CONTAINER))
    parser.add_argument("--database", default=os.getenv("BASEOKB_MYSQL_DATABASE", DEFAULT_DATABASE))
    parser.add_argument("--dsn", default=os.getenv("BASEOKB_MYSQL_DSN", DEFAULT_DSN))
    parser.add_argument("--snapshot-id", default="baseokb-l2-draft-v0.1-20261208")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--reuse-snapshot", action="store_true")
    args = parser.parse_args()

    snapshot_dir = SNAPSHOT_ROOT / args.snapshot_id
    if not snapshot_dir.exists() or args.reuse_snapshot:
        if snapshot_dir.exists() and not args.reuse_snapshot:
            raise RuntimeError(f"snapshot already exists: {snapshot_dir}")
        if snapshot_dir.exists():
            validate_snapshot(snapshot_dir)
        else:
            create_snapshot(args.snapshot_id)
    if args.dry_run:
        validate_snapshot(snapshot_dir)
        print(f"dry-run passed: {snapshot_dir}")
        return 0
    username, password, dsn_database = parse_dsn(args.dsn)
    if args.database != dsn_database:
        raise RuntimeError("database name in --database and --dsn must match")
    if import_snapshot(args.container, args.database, args.snapshot_id, username, password):
        print(f"imported {args.snapshot_id} into {args.database}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
