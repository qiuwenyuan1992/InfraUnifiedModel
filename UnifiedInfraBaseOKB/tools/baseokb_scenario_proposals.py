#!/usr/bin/env python3
"""Create, validate, and review BaseOKB scenario proposals."""

from __future__ import annotations

import json
import subprocess

from tools.mysql_console import quote

MAX_TYPES = 100
MAX_RELATIONS = 200
PROPOSAL_COLUMNS = [
    "source_snapshot_id", "base_scenario_id", "scenario_id", "name", "description",
    "involved_types", "relation_ids", "origin", "status", "validation_status",
    "validation_errors", "created_by", "lock_version",
]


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

def proposal_error(message: str) -> ValueError:
    return ValueError(message)


def load_context(container: str, database: str, snapshot_id: str, username: str, password: str) -> dict:
    output = mysql(
        container,
        database,
        "SELECT l2_type,l2_name FROM baseokb_l2_types "
        f"WHERE snapshot_id={quote(snapshot_id)} ORDER BY l2_type;\n"
        "SELECT relation_id,relation_type,from_type,to_type,traversable FROM baseokb_relations "
        f"WHERE snapshot_id={quote(snapshot_id)} ORDER BY relation_id;\n"
        "SELECT scenario_id FROM baseokb_scenarios "
        f"WHERE snapshot_id={quote(snapshot_id)} ORDER BY scenario_id;\n"
        "SELECT 'proposal_context_complete';",
        username,
        password,
    )
    lines = output.splitlines()
    markers = [index for index, line in enumerate(lines) if line in ("l2_type\tl2_name", "relation_id\trelation_type\tfrom_type\tto_type\ttraversable", "scenario_id")]
    if len(markers) != 3:
        raise RuntimeError("scenario proposal context query failed")
    relation_start = markers[1] + 1
    scenario_start = markers[2] + 1
    type_rows = [line.split("\t") for line in lines[1:relation_start - 1]]
    relation_rows = [line.split("\t") for line in lines[relation_start:scenario_start - 1]]
    scenario_ids = lines[scenario_start:]
    return {
        "types": {row[0] for row in type_rows},
        "type_names": {row[0]: row[1] for row in type_rows},
        "relations": {
            row[0]: {
                "relation_type": row[1],
                "from_type": row[2],
                "to_type": row[3],
                "traversable": row[4] == "1",
            }
            for row in relation_rows
        },
        "scenario_ids": set(scenario_ids),
    }


def parse_list(value: str | list[str], field: str) -> list[str]:
    if isinstance(value, list):
        return value
    if not isinstance(value, str):
        raise RuntimeError(f"{field} must be a list")
    return [item for item in value.replace(",", "|").split("|") if item]


def validate_proposal(payload: dict, context: dict, snapshot_id: str) -> tuple[dict, list[str], list[str]]:
    scenario_id = payload.get("scenario_id", "").strip()
    name = payload.get("name", "").strip()
    description = payload.get("description", "").strip()
    base_scenario_id = (payload.get("base_scenario_id") or "").strip() or None
    involved_types = parse_list(payload.get("involved_types", []), "involved_types")
    relation_ids = parse_list(payload.get("relation_ids", []), "relation_ids")

    errors: list[str] = []
    warnings: list[str] = []
    if not scenario_id or not scenario_id.startswith("sc_"):
        errors.append("scenario_id is required and must start with sc_")
    if base_scenario_id is None and scenario_id in context["scenario_ids"]:
        errors.append(f"scenario_id already exists in snapshot {snapshot_id}")
    if base_scenario_id is not None and base_scenario_id not in context["scenario_ids"]:
        errors.append(f"base_scenario_id does not exist: {base_scenario_id}")
    if not name:
        errors.append("name is required")
    if not description:
        errors.append("description is required")
    if len(involved_types) > MAX_TYPES:
        errors.append(f"involved_types exceeds {MAX_TYPES}")
    if len(relation_ids) > MAX_RELATIONS:
        errors.append(f"relation_ids exceeds {MAX_RELATIONS}")

    for l2_type in involved_types:
        if l2_type not in context["types"]:
            errors.append(f"unknown l2_type: {l2_type}")
    if len(involved_types) != len(set(involved_types)):
        errors.append("involved_types contains duplicates")

    type_set = set(involved_types)
    for relation_id in relation_ids:
        relation = context["relations"].get(relation_id)
        if relation is None:
            errors.append(f"unknown relation_id: {relation_id}")
            continue
        for endpoint in (relation["from_type"], relation["to_type"]):
            if endpoint not in type_set:
                type_set.add(endpoint)
    if len(relation_ids) != len(set(relation_ids)):
        errors.append("relation_ids contains duplicates")
    if relation_ids:
        trigger_relations = [
            context["relations"][relation_id]
            for relation_id in relation_ids
            if relation_id in context["relations"] and context["relations"][relation_id]["relation_type"] == "trigger"
        ]
        for relation in trigger_relations:
            if relation["from_type"] == relation["to_type"]:
                errors.append("trigger relation graph contains a self-loop")
                break
        if has_cycle(trigger_relations):
            errors.append("trigger relation graph contains a cycle")
    else:
        warnings.append("scenario has no relations; it will be a single-point or observation-only scenario")

    proposal = {
        "source_snapshot_id": snapshot_id,
        "base_scenario_id": base_scenario_id,
        "scenario_id": scenario_id,
        "name": name,
        "description": description,
        "involved_types": sorted(type_set),
        "relation_ids": sorted(set(relation_ids)),
        "origin": payload.get("origin", "expert"),
    }
    return proposal, errors, warnings

def parse_proposal_id(value: object) -> int:
    try:
        proposal_id = int(value)
    except (TypeError, ValueError) as error:
        raise proposal_error("proposal_id must be an integer") from error
    if proposal_id <= 0:
        raise proposal_error("proposal_id must be positive")
    return proposal_id


def has_cycle(relations: list[dict]) -> bool:
    adjacency: dict[str, list[str]] = {}
    for relation in relations:
        adjacency.setdefault(relation["from_type"], []).append(relation["to_type"])
    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        if state.get(node) == 1:
            return True
        if state.get(node) == 2:
            return False
        state[node] = 1
        if any(visit(next_node) for next_node in adjacency.get(node, [])):
            return True
        state[node] = 2
        return False

    return any(visit(node) for node in list(adjacency))


def save_proposal(
    container: str,
    database: str,
    snapshot_id: str,
    payload: dict,
    actor: str,
    username: str,
    password: str,
) -> dict:
    context = load_context(container, database, snapshot_id, username, password)
    proposal, errors, warnings = validate_proposal(payload, context, snapshot_id)
    validation_status = "fail" if errors else ("warning" if warnings else "pass")
    validation_payload = {"errors": errors, "warnings": warnings}
    sql = (
        "INSERT INTO baseokb_scenario_proposals("
        "source_snapshot_id,base_scenario_id,scenario_id,name,description,involved_types,relation_ids,"
        "origin,status,validation_status,validation_errors,created_by,lock_version"
        ") VALUES ("
        f"{quote(snapshot_id)},{quote(proposal['base_scenario_id'])},{quote(proposal['scenario_id'])},"
        f"{quote(proposal['name'])},{quote(proposal['description'])},"
        f"{quote('|'.join(proposal['involved_types']))},{quote('|'.join(proposal['relation_ids']))},"
        f"{quote(proposal['origin'])},'draft',{quote(validation_status)},"
        f"{quote(json.dumps(validation_payload, ensure_ascii=False, sort_keys=True))},{quote(actor)},1);\n"
        "SELECT LAST_INSERT_ID();"
    )
    output = mysql(container, database, sql, username, password)
    lines = [line for line in output.splitlines() if line and line != "LAST_INSERT_ID()"]
    if not lines:
        raise RuntimeError("scenario proposal insert did not return proposal_id")
    return {
        "status": "created",
        "proposal_id": int(lines[-1]),
        "validation_status": validation_status,
        **validation_payload,
        "proposal": proposal,
    }

def update_proposal(
    container: str,
    database: str,
    snapshot_id: str,
    proposal_id: int,
    payload: dict,
    actor: str,
    expected_lock_version: int,
    username: str,
    password: str,
) -> dict:
    proposal_id = parse_proposal_id(proposal_id)
    current = load_proposal(container, database, snapshot_id, proposal_id, username, password)
    if current is None:
        raise proposal_error(f"scenario proposal not found: {proposal_id}")
    if current["status"] != "draft":
        raise proposal_error("only draft scenario proposals can be modified")
    if int(current["lock_version"]) != expected_lock_version:
        raise proposal_error("scenario proposal lock version mismatch")

    context = load_context(container, database, snapshot_id, username, password)
    proposal, errors, warnings = validate_proposal(payload, context, snapshot_id)
    validation_status = "fail" if errors else ("warning" if warnings else "pass")
    validation_payload = {"errors": errors, "warnings": warnings}
    sql = (
        "UPDATE baseokb_scenario_proposals SET "
        f"scenario_id={quote(proposal['scenario_id'])},name={quote(proposal['name'])},"
        f"description={quote(proposal['description'])},involved_types={quote('|'.join(proposal['involved_types']))},"
        f"relation_ids={quote('|'.join(proposal['relation_ids']))},validation_status={quote(validation_status)},"
        f"validation_errors={quote(json.dumps(validation_payload, ensure_ascii=False, sort_keys=True))},"
        f"updated_by={quote(actor)},lock_version=lock_version+1 "
        f"WHERE proposal_id={proposal_id} AND status='draft' AND lock_version={expected_lock_version};\n"
        "SELECT ROW_COUNT();"
    )
    output = mysql(container, database, sql, username, password)
    lines = [line for line in output.splitlines() if line and line != "ROW_COUNT()"]
    if not lines or int(lines[-1]) != 1:
        raise proposal_error("scenario proposal lock version mismatch")
    return {
        "status": "updated",
        "proposal_id": proposal_id,
        "validation_status": validation_status,
        "lock_version": expected_lock_version + 1,
        **validation_payload,
        "proposal": proposal,
    }

def load_proposal(
    container: str,
    database: str,
    snapshot_id: str,
    proposal_id: int,
    username: str,
    password: str,
) -> dict | None:
    proposal_id = parse_proposal_id(proposal_id)
    output = mysql(
        container,
        database,
        "SELECT source_snapshot_id,base_scenario_id,scenario_id,name,description,involved_types,relation_ids,origin,status,validation_status,validation_errors,created_by,lock_version "
        "FROM baseokb_scenario_proposals WHERE proposal_id="
        f"{proposal_id};",
        username,
        password,
    )
    lines = output.splitlines()
    columns = PROPOSAL_COLUMNS
    rows = [line.split("\t") for line in lines if line]
    if rows and rows[0] == columns:
        rows = rows[1:]
    if not rows:
        return None
    row = dict(zip(columns, rows[0]))
    if row["source_snapshot_id"] != snapshot_id:
        raise proposal_error(f"scenario proposal belongs to another snapshot: {proposal_id}")
    if row["base_scenario_id"] == "NULL":
        row["base_scenario_id"] = None
    row["proposal_id"] = proposal_id
    row["involved_types"] = row["involved_types"].split("|") if row["involved_types"] else []
    row["relation_ids"] = row["relation_ids"].split("|") if row["relation_ids"] else []
    row["validation_errors"] = json.loads(row["validation_errors"])
    row["lock_version"] = int(row["lock_version"])
    return row

def submit_proposal(
    container: str,
    database: str,
    snapshot_id: str,
    proposal_id: int,
    assigned_reviewer: str,
    actor: str,
    expected_lock_version: int,
    username: str,
    password: str,
) -> dict:
    proposal_id = parse_proposal_id(proposal_id)
    proposal = load_proposal(container, database, snapshot_id, proposal_id, username, password)
    if proposal is None:
        raise proposal_error(f"scenario proposal not found: {proposal_id}")
    if proposal["status"] != "draft":
        raise proposal_error("only draft scenario proposals can be submitted")
    if proposal["validation_status"] == "fail":
        raise proposal_error("scenario proposal validation failed")
    if int(proposal["lock_version"]) != expected_lock_version:
        raise proposal_error("scenario proposal lock version mismatch")

    sql = (
        "UPDATE baseokb_scenario_proposals SET status='in_review',submitted_by="
        f"{quote(actor)},submitted_at=NOW(),updated_by={quote(actor)},lock_version=lock_version+1 "
        f"WHERE proposal_id={proposal_id} AND status='draft' AND validation_status<>'fail' AND lock_version={expected_lock_version};\n"
        "SELECT ROW_COUNT();"
    )
    output = mysql(container, database, sql, username, password)
    lines = [line for line in output.splitlines() if line and line != "ROW_COUNT()"]
    if not lines or int(lines[-1]) != 1:
        raise proposal_error("scenario proposal lock version mismatch")
    return {
        "status": "submitted",
        "proposal_id": proposal_id,
        "proposal_status": "in_review",
        "lock_version": expected_lock_version + 1,
    }
