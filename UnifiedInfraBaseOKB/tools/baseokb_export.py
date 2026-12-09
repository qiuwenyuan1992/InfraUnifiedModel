#!/usr/bin/env python3
"""Generate deterministic BaseOKB CSV exports from MySQL review state."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parents[1]
EXPORT_ROOT = MODULE_DIR / "exports"
DEFAULT_CONTAINER = "mysql_docker-mysql_1"
DEFAULT_DATABASE = "baseokb"
DEFAULT_DSN = "root:@tcp(127.0.0.1:3306)/baseokb"
EXPORTER_VERSION = "baseokb-exporter-v1"


def parse_dsn(dsn: str) -> tuple[str, str, str]:
    if "@tcp(" not in dsn:
        raise ValueError("DSN must look like user:password@tcp(host:port)/database")
    credentials, _ = dsn.split("@tcp(", 1)
    username, password = credentials.split(":", 1)
    return username, password, dsn.rsplit("/", 1)[-1]


def mysql(container: str, database: str, sql: str, username: str, password: str) -> str:
    result = subprocess.run(
        ["podman", "exec", "-i", container, "mysql", "--default-character-set=utf8mb4", f"-u{username}", f"-p{password}"],
        input=f"USE `{database}`;\n{sql}",
        text=True,
        capture_output=True,
        check=False,
    )
    errors = [line for line in result.stderr.splitlines() if "Using a password" not in line]
    if result.returncode:
        raise RuntimeError("\n".join(errors).strip())
    return result.stdout


def parse_tabular(output: str, columns: list[str]) -> list[dict]:
    lines = [line for line in output.splitlines() if line]
    if not lines:
        return []
    if lines[0].split("\t") == columns:
        lines = lines[1:]
    return [dict(zip(columns, line.split("\t"))) for line in lines]


def csv_bytes(columns: list[str], rows: list[dict]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def query_value(sql: str) -> str:
    return json.dumps(sql, ensure_ascii=False)


def fetch_export_data(
    container: str,
    database: str,
    snapshot_id: str,
    username: str,
    password: str,
) -> tuple[dict[str, list[dict]], str | None]:
    queries = {
        "l2-types.csv": (
            ["l2_type", "l2_name", "status", "evidence_basis", "incident_support_count", "candidate_count", "rule_count", "enabled_count", "domains", "current_state"],
            "SELECT t.l2_type,t.l2_name,t.status,t.evidence_basis,t.incident_support_count,t.candidate_count,t.rule_count,t.enabled_count,t.domains,COALESCE(s.current_state,'unreviewed') current_state "
            "FROM baseokb_l2_types t LEFT JOIN baseokb_review_states s ON s.snapshot_id=t.snapshot_id AND s.subject_type='l2_type' AND s.subject_id=t.l2_type "
            f"WHERE t.snapshot_id={query_value(snapshot_id)} ORDER BY t.l2_type;",
        ),
        "families.csv": (
            ["domain", "family_type", "family_name", "fault_description", "discriminator", "rule_count", "enabled_count", "max_severity_normalized", "confidence", "review_status", "current_state", "review_order", "candidate_types", "example_rules"],
            "SELECT f.domain,f.family_type,f.family_name,f.fault_description,f.discriminator,f.rule_count,f.enabled_count,f.max_severity_normalized,f.confidence,f.review_status,COALESCE(s.current_state,'unreviewed') current_state,f.review_order,f.candidate_types,f.example_rules "
            "FROM baseokb_families f LEFT JOIN baseokb_review_states s ON s.snapshot_id=f.snapshot_id AND s.subject_type='family' AND s.subject_id=f.family_type "
            f"WHERE f.snapshot_id={query_value(snapshot_id)} ORDER BY f.domain,f.review_order,f.family_type;",
        ),
        "relations.csv": (
            ["relation_id", "relation_type", "from_type", "to_type", "traversable", "evidence_basis", "incident_support_count", "propagation_kind", "current_state"],
            "SELECT r.relation_id,r.relation_type,r.from_type,r.to_type,r.traversable,r.evidence_basis,r.incident_support_count,COALESCE(j.propagation_kind,'') propagation_kind,COALESCE(s.current_state,'unreviewed') current_state "
            "FROM baseokb_relations r LEFT JOIN baseokb_cross_domain_judgments j ON j.snapshot_id=r.snapshot_id AND j.relation_id=r.relation_id "
            "LEFT JOIN baseokb_review_states s ON s.snapshot_id=r.snapshot_id AND s.subject_type='relation' AND s.subject_id=r.relation_id "
            f"WHERE r.snapshot_id={query_value(snapshot_id)} ORDER BY r.relation_id;",
        ),
    }
    result: dict[str, list[dict]] = {}
    for name, (columns, sql) in queries.items():
        result[name] = parse_tabular(mysql(container, database, sql, username, password), columns)

    head = mysql(
        container,
        database,
        f"SELECT COALESCE(MAX(e.review_event_id),0) FROM baseokb_review_events e JOIN baseokb_review_tasks t USING (review_task_id) WHERE t.snapshot_id={query_value(snapshot_id)};",
        username,
        password,
    ).strip().splitlines()[-1]
    return result, head


def current_event_head(
    container: str,
    database: str,
    snapshot_id: str,
    username: str,
    password: str,
) -> int:
    data, head = fetch_export_data(container, database, snapshot_id, username, password)
    del data
    return int(head or 0)


def run_export(
    container: str,
    database: str,
    snapshot_id: str,
    export_id: str,
    username: str,
    password: str,
) -> dict:
    data, event_head = fetch_export_data(container, database, snapshot_id, username, password)
    stable_export_id = f"{snapshot_id}-review-{int(event_head or 0)}"
    if export_id != stable_export_id:
        raise RuntimeError("export_id must be snapshot_id plus review event head")
    target = EXPORT_ROOT / export_id
    target.mkdir(parents=True, exist_ok=True)
    files: list[dict] = []
    payloads: dict[str, bytes] = {}
    for name, rows in data.items():
        columns = next(
            columns for file_name, (columns, _) in {
                "l2-types.csv": (["l2_type", "l2_name", "status", "evidence_basis", "incident_support_count", "candidate_count", "rule_count", "enabled_count", "domains", "current_state"], None),
                "families.csv": (["domain", "family_type", "family_name", "fault_description", "discriminator", "rule_count", "enabled_count", "max_severity_normalized", "confidence", "review_status", "current_state", "review_order", "candidate_types", "example_rules"], None),
                "relations.csv": (["relation_id", "relation_type", "from_type", "to_type", "traversable", "evidence_basis", "incident_support_count", "propagation_kind", "current_state"], None),
            }.items() if file_name == name
        )
        payload = csv_bytes(columns, rows)
        payloads[name] = payload
        files.append({
            "name": name,
            "row_count": len(rows),
            "sha256": hashlib.sha256(payload).hexdigest(),
        })
    manifest = {
        "snapshot_id": snapshot_id,
        "review_event_head": int(event_head or 0),
        "exporter_version": EXPORTER_VERSION,
        "files": files,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    existing_manifest_path = target / "manifest.json"
    if existing_manifest_path.exists():
        existing_manifest = json.loads(existing_manifest_path.read_text(encoding="utf-8"))
        if (
            existing_manifest.get("snapshot_id") != snapshot_id
            or existing_manifest.get("review_event_head") != int(event_head or 0)
            or existing_manifest.get("files") != files
        ):
            raise RuntimeError("export_id_conflict")
        for name, payload in payloads.items():
            if (target / name).read_bytes() != payload:
                raise RuntimeError("export_id_conflict")
        result = dict(existing_manifest)
        result["status"] = "already_exists"
        result["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
        result["export_id"] = export_id
        result["target"] = str(target)
        return result
    for name, payload in payloads.items():
        (target / name).write_bytes(payload)
    (target / "manifest.json").write_bytes(manifest_bytes)
    manifest["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
    manifest["export_id"] = export_id
    manifest["target"] = str(target)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--container", default=os.getenv("BASEOKB_MYSQL_CONTAINER", DEFAULT_CONTAINER))
    parser.add_argument("--database", default=os.getenv("BASEOKB_MYSQL_DATABASE", DEFAULT_DATABASE))
    parser.add_argument("--dsn", default=os.getenv("BASEOKB_MYSQL_DSN", DEFAULT_DSN))
    parser.add_argument("--snapshot-id", required=True)
    parser.add_argument("--export-id", required=True)
    args = parser.parse_args()
    username, password, database = parse_dsn(args.dsn)
    if args.database != database:
        raise RuntimeError("database name in --database and --dsn must match")
    result = run_export(args.container, args.database, args.snapshot_id, args.export_id, username, password)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
