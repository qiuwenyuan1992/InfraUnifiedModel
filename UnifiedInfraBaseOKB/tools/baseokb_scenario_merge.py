#!/usr/bin/env python3
"""Merge approved BaseOKB scenario proposals into a new immutable snapshot."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from tools.baseokb_scenario_proposals import load_proposal
from tools.baseokb_snapshot_import import (
    CSV_FILES,
    MODEL_FILES,
    MODEL_VERSION,
    REVIEW_DIR,
    SNAPSHOT_ROOT,
    import_snapshot,
    load_json,
    sha256,
    validate_snapshot,
)
from tools.mysql_console import quote

MERGE_VERSION = "baseokb-merge-v1"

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

def approved_proposals(
    container: str,
    database: str,
    snapshot_id: str,
    username: str,
    password: str,
) -> list[dict]:
    output = mysql(
        container,
        database,
        "SELECT proposal_id FROM baseokb_scenario_proposals "
        f"WHERE source_snapshot_id={quote(snapshot_id)} AND status='approved' "
        "ORDER BY proposal_id;",
        username,
        password,
    )
    proposals = []
    for line in output.splitlines():
        if line.isdigit():
            proposal = load_proposal(container, database, snapshot_id, int(line), username, password)
            if proposal is not None:
                proposals.append(proposal)
    return proposals

def create_merged_snapshot(source_snapshot_id: str, proposals: list[dict]) -> Path:
    if not proposals:
        raise ValueError("no approved scenario proposals")

    scenario_count = len(proposals)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    snapshot_id = f"{source_snapshot_id}-scenario-{timestamp}"
    snapshot_dir = SNAPSHOT_ROOT / snapshot_id
    if snapshot_dir.exists():
        raise RuntimeError(f"snapshot already exists: {snapshot_dir}")
    data_dir = snapshot_dir / "data"
    data_dir.mkdir(parents=True)

    for name in CSV_FILES:
        shutil.copy2(REVIEW_DIR / name, data_dir / name)

    scenarios = load_json(REVIEW_DIR.parent.parent / "model" / "scenarios.json")
    scenario_relations = load_json(REVIEW_DIR.parent.parent / "model" / "scenario_relations.json")
    by_id = {row["scenario_id"]: row for row in scenarios["scenarios"]}
    relation_rows = list(scenario_relations["relations"])

    for proposal in proposals:
        scenario = {
            "scenario_id": proposal["scenario_id"],
            "name": proposal["name"],
            "description": proposal["description"],
            "involved_types": proposal["involved_types"],
        }
        if proposal["base_scenario_id"]:
            base_id = proposal["base_scenario_id"]
            if base_id not in by_id:
                raise ValueError(f"base scenario not found: {base_id}")
            by_id[base_id] = scenario
        else:
            if proposal["scenario_id"] in by_id:
                raise ValueError(f"scenario already exists: {proposal['scenario_id']}")
            by_id[proposal["scenario_id"]] = scenario
        relation_rows = [
            row for row in relation_rows if row["scenario_id"] != proposal["scenario_id"]
        ]
        relation_rows.extend(
            {"scenario_id": proposal["scenario_id"], "relation_id": relation_id}
            for relation_id in proposal["relation_ids"]
        )

    scenarios["scenarios"] = sorted(by_id.values(), key=lambda row: row["scenario_id"])
    scenario_relations["relations"] = sorted(
        relation_rows, key=lambda row: (row["scenario_id"], row["relation_id"])
    )
    (data_dir / "scenarios.json").write_text(
        json.dumps(scenarios, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (data_dir / "scenario_relations.json").write_text(
        json.dumps(scenario_relations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name in MODEL_FILES:
        if name in ("scenarios.json", "scenario_relations.json"):
            continue
        source = REVIEW_DIR.parent.parent / "model" / name
        shutil.copy2(source, data_dir / name)

    manifest = {
        "snapshot_id": snapshot_id,
        "model_version": MODEL_VERSION,
        "importer_version": MERGE_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": [],
        "counts": {},
    }
    for name in CSV_FILES:
        path = data_dir / name
        with path.open(encoding="utf-8", newline="") as source:
            row_count = sum(1 for _ in csv.DictReader(source))
        manifest["files"].append({"name": name, "kind": "csv", "sha256": sha256(path), "row_count": row_count})
        manifest["counts"][name] = row_count
    for name in MODEL_FILES:
        path = data_dir / name
        parsed = load_json(path)
        root_key = next(key for key, value in parsed.items() if isinstance(value, list))
        manifest["files"].append({
            "name": name,
            "kind": "json",
            "sha256": sha256(path),
            "row_count": len(parsed[root_key]),
        })
        manifest["counts"][name] = len(parsed[root_key])
    source_manifest = "\n".join(
        f"{row['sha256']}  {row['name']}" for row in manifest["files"]
    )
    manifest["source_manifest_hash"] = hashlib.sha256(source_manifest.encode("utf-8")).hexdigest()
    (snapshot_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    validate_snapshot(snapshot_dir)
    return snapshot_dir

def mark_proposals_merged(
    container: str,
    database: str,
    snapshot_id: str,
    merged_snapshot_id: str,
    proposal_ids: list[int],
    username: str,
    password: str,
) -> None:
    values = ",".join(str(proposal_id) for proposal_id in proposal_ids)
    mysql(
        container,
        database,
        "UPDATE baseokb_scenario_proposals SET status='merged',merged_snapshot_id="
        f"{quote(merged_snapshot_id)} WHERE source_snapshot_id={quote(snapshot_id)} "
        f"AND status='approved' AND proposal_id IN ({values});",
        username,
        password,
    )

def merge_approved_proposals(
    container: str,
    database: str,
    snapshot_id: str,
    username: str,
    password: str,
) -> dict:
    proposals = approved_proposals(container, database, snapshot_id, username, password)
    snapshot_dir = create_merged_snapshot(snapshot_id, proposals)
    merged_snapshot_id = snapshot_dir.name
    import_snapshot(container, database, merged_snapshot_id, username, password)
    mark_proposals_merged(
        container,
        database,
        snapshot_id,
        merged_snapshot_id,
        [int(row["proposal_id"]) for row in proposals],
        username,
        password,
    )
    return {
        "status": "merged",
        "snapshot_id": merged_snapshot_id,
        "proposal_ids": [int(row["proposal_id"]) for row in proposals],
    }
