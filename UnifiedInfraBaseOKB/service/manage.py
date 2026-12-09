#!/usr/bin/env python3
"""BaseOKB 独立管理服务：只读管理视图，不依赖 UnifiedInfraOKB。

从 BaseOKB 权威模型和 generated/review/l2_alert_lineage.csv 读取数据。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tools.baseokb_review import (
    create_task,
    existing_event,
    parse_dsn as parse_review_dsn,
    replay,
    transition,
)
from tools.baseokb_scenario_proposals import (
    save_proposal,
    submit_proposal,
    update_proposal,
)
from tools.mysql_console import mysql as mysql_command, parse_tabular, quote
from tools.baseokb_review import rows as review_rows
from tools.baseokb_llm import LlmClient, generate_proposal
from tools.baseokb_scenario_merge import merge_approved_proposals
from tools import baseokb_export
from tools.baseokb_export import current_event_head, run_export

MODULE_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = MODULE_DIR.parent
MODEL_DIR = MODULE_DIR / "model"
REVIEW_DIR = MODULE_DIR / "generated/review"
STATIC_DIR = MODULE_DIR / "service/static"
MAX_LIMIT = 200
DEFAULT_LIMIT = 50
DEFAULT_MYSQL_CONTAINER = "mysql_docker-mysql_1"
DEFAULT_MYSQL_DATABASE = "baseokb"
DEFAULT_SNAPSHOT_ID = "baseokb-l2-draft-v0.1-20261208"
DEFAULT_REVIEWERS = ["qiuwenyuan"]
EXPORT_FILE_NAMES = {"manifest.json", "l2-types.csv", "families.csv", "relations.csv"}

OBSERVATION_TYPES = {
    "infra.observation.visibility_loss": {
        "l2_name": "观测可见性丢失",
        "domains": "dci|network|server",
    },
    "infra.observation.thermal_effect_pending": {
        "l2_name": "热影响待判定",
        "domains": "dci|network|server",
    },
}


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class Repository:
    def __init__(self, mode: str = "mysql", container: str = DEFAULT_MYSQL_CONTAINER, database: str = DEFAULT_MYSQL_DATABASE, username: str = "root", password: str = "", snapshot_id: str = DEFAULT_SNAPSHOT_ID):
        self.types: list[dict] = []
        self.rules: list[dict] = []
        self.relations: list[dict] = []
        self.scenarios: list[dict] = []
        self.families: list[dict] = []
        self.judgments: dict[str, dict] = {}
        self.relation_by_id: dict[str, dict] = {}
        self.scenario_by_id: dict[str, dict] = {}
        self.type_by_id: dict[str, dict] = {}
        self.mode = mode
        self.container = container
        self.database = database
        self.username = username
        self.password = password
        self.snapshot_id = snapshot_id

    def load(self):
        if self.mode == "mysql":
            return self.load_mysql()
        return self.load_local()

    def mysql(self, sql: str) -> str:
        return mysql_command(self.container, f"USE `{self.database}`;\n{sql}", self.username, self.password)

    def tabular(self, sql: str, columns: list[str]) -> list[dict]:
        return parse_tabular(self.mysql(sql), columns)

    def load_mysql(self):
        snapshot = quote(self.snapshot_id)
        self.types = self.tabular(
            "SELECT l2_type,l2_name,status,evidence_basis,incident_support_count,candidate_count,rule_count,enabled_count,domains "
            f"FROM baseokb_l2_types WHERE snapshot_id={snapshot} ORDER BY l2_type;",
            ["l2_type", "l2_name", "status", "evidence_basis", "incident_support_count", "candidate_count", "rule_count", "enabled_count", "domains"],
        )
        for row in self.types:
            for key in ("incident_support_count", "candidate_count", "rule_count", "enabled_count"):
                row[key] = int(row[key])

        self.rules = self.tabular(
            "SELECT record_uid,source_rule_id,rule_name,domain,channel,enabled,candidate_fault_type,family_type,l2_type,semantic_role,scenario_ids,relation_ids,relation_conditions,evidence_basis,incident_support_count,raw_ref "
            f"FROM baseokb_alert_rules WHERE snapshot_id={snapshot} ORDER BY record_uid;",
            ["record_uid", "source_rule_id", "rule_name", "domain", "channel", "enabled", "candidate_fault_type", "family_type", "l2_type", "semantic_role", "scenario_ids", "relation_ids", "relation_conditions", "evidence_basis", "incident_support_count", "raw_ref"],
        )
        for row in self.rules:
            row["enabled"] = row["enabled"] == "1"
            row["incident_support_count"] = int(row["incident_support_count"])
            for key in ("scenario_ids", "relation_ids", "relation_conditions"):
                row[key] = row[key].split("|") if row[key] else []

        families = self.tabular(
            "SELECT f.domain,f.family_type,f.family_name,f.fault_description,f.discriminator,f.rule_count,f.enabled_count,f.max_severity_normalized,f.confidence,f.review_status,f.candidate_types,f.example_rules,f.review_order,"
            "(SELECT GROUP_CONCAT(DISTINCT c.l2_type ORDER BY c.l2_type SEPARATOR '|') FROM baseokb_candidates c WHERE c.snapshot_id=f.snapshot_id AND c.family_type=f.family_type AND c.l2_type IS NOT NULL) AS l2_types,"
            "t.review_task_id,t.assigned_reviewer,t.state,t.lock_version "
            "FROM baseokb_families f LEFT JOIN baseokb_review_tasks t ON t.snapshot_id=f.snapshot_id AND t.subject_type='family' AND t.subject_id=f.family_type "
            f"WHERE f.snapshot_id={snapshot} ORDER BY f.domain,f.review_order,f.family_type;",
            ["domain", "family_type", "family_name", "fault_description", "discriminator", "rule_count", "enabled_count", "max_severity_normalized", "confidence", "review_status", "candidate_types", "example_rules", "review_order", "l2_types", "review_task_id", "assigned_reviewer", "state", "lock_version"],
        )
        for row in families:
            row["candidate_types"] = row["candidate_types"].split("|") if row["candidate_types"] else []
            row["example_rules"] = row["example_rules"].split("|") if row["example_rules"] else []
            row["l2_types"] = row["l2_types"].split("|") if row["l2_types"] and row["l2_types"] != "NULL" else []
            row["rule_count"] = int(row["rule_count"])
            row["enabled_count"] = int(row["enabled_count"])
            row["review_order"] = int(row["review_order"])
            row["review_task"] = None
            if row["review_task_id"] != "NULL":
                row["review_task"] = {
                    "review_task_id": int(row["review_task_id"]),
                    "assigned_reviewer": row["assigned_reviewer"],
                    "state": row["state"],
                    "lock_version": int(row["lock_version"]),
                }
            for key in ("review_task_id", "assigned_reviewer", "state", "lock_version"):
                row.pop(key)
        self.families = families

        scenario_relation_rows = self.tabular(
            "SELECT scenario_id,relation_id "
            f"FROM baseokb_scenario_relations WHERE snapshot_id={snapshot} ORDER BY scenario_id,relation_id;",
            ["scenario_id", "relation_id"],
        )
        scenario_relations: dict[str, list[str]] = defaultdict(list)
        for row in scenario_relation_rows:
            scenario_relations[row["relation_id"]].append(row["scenario_id"])

        judgments = {
            row["relation_id"]: row
            for row in self.tabular(
                "SELECT relation_id,propagation_kind,from_object_domain,to_object_domain,scope_judgment,review_basis "
                f"FROM baseokb_cross_domain_judgments WHERE snapshot_id={snapshot};",
                ["relation_id", "propagation_kind", "from_object_domain", "to_object_domain", "scope_judgment", "review_basis"],
            )
        }
        relation_rows = self.tabular(
            "SELECT relation_id,relation_type,traversable,from_type,to_type,evidence_basis,incident_support_count "
            f"FROM baseokb_relations WHERE snapshot_id={snapshot} ORDER BY relation_id;",
            ["relation_id", "relation_type", "traversable", "from_type", "to_type", "evidence_basis", "incident_support_count"],
        )
        condition_rows = self.tabular(
            "SELECT relation_id,condition_key "
            f"FROM baseokb_relation_conditions WHERE snapshot_id={snapshot} ORDER BY relation_id,condition_key;",
            ["relation_id", "condition_key"],
        )
        conditions_by_relation: dict[str, list[str]] = defaultdict(list)
        for row in condition_rows:
            conditions_by_relation[row["relation_id"]].append(row["condition_key"])
        for row in relation_rows:
            judgment = judgments.get(row["relation_id"], {})
            self.relations.append({
                **row,
                "traversable": row["traversable"] == "1",
                "incident_support_count": int(row["incident_support_count"]),
                "conditions": conditions_by_relation.get(row["relation_id"], []),
                "propagation_kind": judgment.get("propagation_kind", ""),
                "from_object_domain": judgment.get("from_object_domain", ""),
                "to_object_domain": judgment.get("to_object_domain", ""),
                "cross_domain_review_basis": judgment.get("review_basis", ""),
                "scenario_ids": sorted(scenario_relations.get(row["relation_id"], [])),
            })
        self.relation_by_id = {row["relation_id"]: row for row in self.relations}
        self.type_by_id = {row["l2_type"]: row for row in self.types}

        relation_ids = set(self.relation_by_id)
        scenario_rows = self.tabular(
            "SELECT scenario_id,name,description "
            f"FROM baseokb_scenarios WHERE snapshot_id={snapshot} ORDER BY scenario_id;",
            ["scenario_id", "name", "description"],
        )
        for row in scenario_rows:
            refs = [item["relation_id"] for item in scenario_relation_rows if item["scenario_id"] == row["scenario_id"] and item["relation_id"] in relation_ids]
            self.scenarios.append({
                **row,
                "relation_ids": refs,
                "trigger_chains": self.trigger_chains(refs),
            })
        self.scenario_by_id = {row["scenario_id"]: row for row in self.scenarios}
        return self

    def load_local(self):
        type_rows = load_csv(REVIEW_DIR / "l2_type_draft.csv")
        for row in type_rows:
            self.types.append({
                "l2_type": row["l2_type"],
                "l2_name": row["l2_name"],
                "status": row["status"],
                "evidence_basis": row["evidence_basis"],
                "incident_support_count": int(row["incident_support_count"]),
                "candidate_count": int(row["candidate_count"]),
                "rule_count": int(row["rule_count"]),
                "enabled_count": int(row["enabled_count"]),
                "domains": row["domains"],
            })
        for l2_type, meta in OBSERVATION_TYPES.items():
            self.types.append({
                "l2_type": l2_type,
                "l2_name": meta["l2_name"],
                "status": "draft",
                "evidence_basis": "expert_hypothesis",
                "incident_support_count": 0,
                "candidate_count": 0,
                "rule_count": 0,
                "enabled_count": 0,
                "domains": meta["domains"],
            })

        for row in load_csv(REVIEW_DIR / "l2_alert_lineage.csv"):
            self.rules.append({
                "record_uid": row["record_uid"],
                "source_rule_id": row["source_rule_id"],
                "rule_name": row["rule_name"],
                "domain": row["domain"],
                "channel": row["channel"],
                "enabled": row["enabled"] == "True",
                "candidate_fault_type": row["candidate_fault_type"],
                "family_type": row["family_type"],
                "l2_type": row["l2_type"],
                "l2_name": row["l2_name"],
                "semantic_role": row["semantic_role"],
                "scenario_ids": row["scenario_ids"].split("|") if row["scenario_ids"] else [],
                "relation_ids": row["relation_ids"].split("|") if row["relation_ids"] else [],
                "relation_conditions": row["relation_conditions"].split("|") if row["relation_conditions"] else [],
                "evidence_basis": row["evidence_basis"],
                "incident_support_count": int(row["incident_support_count"]),
                "raw_ref": row["raw_ref"],
            })

        for domain in ("server", "network", "dci"):
            for row in load_csv(REVIEW_DIR / f"{domain}_type_families.csv"):
                self.families.append({
                    "domain": row["domain"],
                    "family_type": row["family_type"],
                    "family_name": row["family_name"],
                    "fault_description": row["fault_description"],
                    "discriminator": row["discriminator"],
                    "rule_count": int(row["rule_count"]),
                    "enabled_count": int(row["enabled_count"]),
                    "max_severity_normalized": row["max_severity_normalized"],
                    "confidence": row["confidence"],
                    "review_status": row["review_status"],
                    "candidate_types": row["candidate_types"].split("|"),
                    "example_rules": row["example_rules"].split("|"),
                    "review_order": int(row["review_order"]),
                })
        self.families.sort(key=lambda row: (row["domain"], row["review_order"]))
        candidate_l2_types = {
            row["candidate_fault_type"]: row["l2_type"]
            for row in load_csv(REVIEW_DIR / "l2_candidate_mapping_draft.csv")
            if row["l2_type"]
        }
        for family in self.families:
            family["l2_types"] = sorted({
                candidate_l2_types[candidate]
                for candidate in family["candidate_types"]
                if candidate in candidate_l2_types
            })

        scenario_relation_rows = load_json(MODEL_DIR / "scenario_relations.json")["relations"]
        scenario_relations: dict[str, list[str]] = defaultdict(list)
        for row in scenario_relation_rows:
            scenario_relations[row["relation_id"]].append(row["scenario_id"])

        judgments = load_json(MODEL_DIR / "cross_domain_propagation_judgments.json")["judgments"]
        self.judgments = {row["relation_id"]: row for row in judgments}
        for row in load_json(MODEL_DIR / "l2_relations.json")["relations"]:
            judgment = self.judgments.get(row["id"], {})
            self.relations.append({
                "relation_id": row["id"],
                "relation_type": row["relation"],
                "traversable": row["traversable"],
                "from_type": row["from"],
                "to_type": row["to"],
                "conditions": list(row.get("conditions", {}).keys()),
                "propagation_kind": judgment.get("propagation_kind", ""),
                "from_object_domain": judgment.get("from_object_domain", ""),
                "to_object_domain": judgment.get("to_object_domain", ""),
                "cross_domain_review_basis": judgment.get("review_basis", ""),
                "evidence_basis": row["evidence_basis"],
                "incident_support_count": row["incident_support_count"],
                "scenario_ids": sorted(scenario_relations.get(row["id"], [])),
            })
        self.relation_by_id = {row["relation_id"]: row for row in self.relations}
        self.type_by_id = {row["l2_type"]: row for row in self.types}

        relation_ids = set(self.relation_by_id)
        for row in load_json(MODEL_DIR / "scenarios.json")["scenarios"]:
            refs = [
                ref["relation_id"] for ref in scenario_relation_rows
                if ref["scenario_id"] == row["scenario_id"] and ref["relation_id"] in relation_ids
            ]
            self.scenarios.append({
                "scenario_id": row["scenario_id"],
                "name": row["name"],
                "description": row["description"],
                "relation_ids": refs,
                "trigger_chains": self.trigger_chains(refs),
            })
        self.scenario_by_id = {row["scenario_id"]: row for row in self.scenarios}
        return self

    def trigger_chains(self, relation_ids: list[str]) -> list[dict]:
        relations = [self.relation_by_id[id] for id in relation_ids]
        trigger_relations = [
            relation for relation in relations if relation["relation_type"] == "trigger"
        ]
        by_from: dict[str, list[dict]] = defaultdict(list)
        for relation in trigger_relations:
            by_from[relation["from_type"]].append(relation)

        targets = {relation["to_type"] for relation in trigger_relations}
        roots = [
            relation["from_type"] for relation in trigger_relations
            if relation["from_type"] not in targets
        ]
        chains: list[dict] = []

        def walk(current: str, path: list[str], relations_path: list[dict]):
            next_relations = by_from.get(current, [])
            if not next_relations:
                if len(path) > 1:
                    chains.append({
                        "types": path[:],
                        "type_names": [self.type_by_id.get(item, {}).get("l2_name", item) for item in path],
                        "relations": [
                            {
                                "relation_id": relation["relation_id"],
                                "from_type": relation["from_type"],
                                "to_type": relation["to_type"],
                                "conditions": relation["conditions"],
                            }
                            for relation in relations_path
                        ],
                    })
                return
            for relation in next_relations:
                if relation["to_type"] in path:
                    continue
                walk(
                    relation["to_type"],
                    path + [relation["to_type"]],
                    relations_path + [relation],
                )

        for root in roots:
            walk(root, [root], [])
        return chains


def paginate(rows: list[dict], limit: int, offset: int) -> dict:
    return {"rows": rows[offset:offset + limit], "total": len(rows)}


def filter_types(repo: Repository, params: dict) -> list[dict]:
    q = params.get("q", [""])[0].lower()
    domain = params.get("domain", [""])[0]
    result = repo.types
    if q:
        result = [row for row in result if q in row["l2_type"].lower() or q in row["l2_name"].lower()]
    if domain:
        result = [row for row in result if domain in row["domains"].split("|")]
    return result


def filter_rules(repo: Repository, params: dict) -> list[dict]:
    q = params.get("q", [""])[0].lower()
    domain = params.get("domain", [""])[0]
    l2_type = params.get("l2_type", [""])[0]
    enabled = params.get("enabled", [""])[0]
    result = repo.rules
    if q:
        result = [
            row for row in result
            if q in row["record_uid"].lower() or q in row["rule_name"].lower()
            or q in row["candidate_fault_type"].lower() or q in row["family_type"].lower()
        ]
    if domain:
        result = [row for row in result if row["domain"] == domain]
    if l2_type:
        result = [row for row in result if row["l2_type"] == l2_type]
    if enabled in ("true", "false"):
        expected = enabled == "true"
        result = [row for row in result if row["enabled"] is expected]
    return result

def filter_families(repo: Repository, params: dict) -> list[dict]:
    q = params.get("q", [""])[0].lower()
    domain = params.get("domain", [""])[0]
    review_status = params.get("review_status", [""])[0]
    confidence = params.get("confidence", [""])[0]
    l2_type = params.get("l2_type", [""])[0]
    result = repo.families
    if q:
        result = [
            row for row in result
            if q in row["family_type"].lower() or q in row["family_name"].lower()
            or q in row["fault_description"].lower() or q in row["discriminator"].lower()
            or any(q in candidate.lower() for candidate in row["candidate_types"])
        ]
    if domain:
        result = [row for row in result if row["domain"] == domain]
    if review_status:
        result = [row for row in result if row["review_status"] == review_status]
    if confidence:
        result = [row for row in result if row["confidence"] == confidence]
    if l2_type:
        result = [row for row in result if l2_type in row["l2_types"]]
    return result


def filter_scenarios(repo: Repository, params: dict) -> list[dict]:
    q = params.get("q", [""])[0].lower()
    if not q:
        return repo.scenarios
    return [row for row in repo.scenarios if q in row["scenario_id"].lower() or q in row["name"].lower() or q in row["description"].lower()]


def filter_relations(repo: Repository, params: dict) -> list[dict]:
    q = params.get("q", [""])[0].lower()
    relation_type = params.get("relation_type", [""])[0]
    propagation_kind = params.get("propagation_kind", [""])[0]
    result = repo.relations
    if q:
        result = [row for row in result if q in row["relation_id"].lower() or q in row["from_type"].lower() or q in row["to_type"].lower()]
    if relation_type:
        result = [row for row in result if row["relation_type"] == relation_type]
    if propagation_kind:
        result = [row for row in result if row["propagation_kind"] == propagation_kind]
    return result


def limit_offset(params: dict) -> tuple[int, int]:
    try:
        limit = int(params.get("limit", [DEFAULT_LIMIT])[0])
    except ValueError:
        limit = DEFAULT_LIMIT
    try:
        offset = int(params.get("offset", ["0"])[0])
    except ValueError:
        offset = 0
    return max(1, min(limit, MAX_LIMIT)), max(0, offset)


class Handler(BaseHTTPRequestHandler):
    repo: Repository
    mysql_container: str = os.getenv("BASEOKB_MYSQL_CONTAINER", "mysql_docker-mysql_1")
    mysql_database: str = "baseokb"
    mysql_username: str = "root"
    mysql_password: str = ""
    snapshot_id: str = os.getenv("BASEOKB_SNAPSHOT_ID", "baseokb-l2-draft-v0.1-20261208")
    reviewers: list[str] = [name.strip() for name in os.getenv("BASEOKB_REVIEWERS", ",".join(DEFAULT_REVIEWERS)).split(",") if name.strip()]

    def review_events(self, subject_type: str, subject_id: str) -> dict:
        output = mysql_command(
            self.mysql_container,
            f"USE `{self.mysql_database}`;\n"
            "SELECT e.review_event_id,e.event_type,e.old_state,e.new_state,e.actor,e.rationale,e.evidence_refs,e.created_at "
            "FROM baseokb_review_events e JOIN baseokb_review_tasks t USING (review_task_id) "
            f"WHERE t.snapshot_id={quote(self.snapshot_id)} AND t.subject_type={quote(subject_type)} AND t.subject_id={quote(subject_id)} "
            "ORDER BY e.review_event_id;",
            self.mysql_username,
            self.mysql_password,
        )
        columns = ["review_event_id", "event_type", "old_state", "new_state", "actor", "rationale", "evidence_refs", "created_at"]
        parsed = review_rows(output)
        if parsed and parsed[0][0] == "review_event_id":
            parsed = parsed[1:]
        events = [dict(zip(columns, row)) for row in parsed]
        return {"rows": events, "total": len(events)}

    def review_tasks(self, params: dict) -> dict:
        snapshot = quote(self.snapshot_id)
        conditions = [f"t.snapshot_id={snapshot}"]
        state = params.get("state", [""])[0]
        reviewer = params.get("assigned_reviewer", [""])[0]
        subject_type = params.get("subject_type", [""])[0]
        subject_id = params.get("subject_id", [""])[0]
        if state:
            conditions.append(f"t.state={quote(state)}")
        if reviewer:
            conditions.append(f"t.assigned_reviewer={quote(reviewer)}")
        if subject_type:
            conditions.append(f"t.subject_type={quote(subject_type)}")
        if subject_id:
            conditions.append(f"t.subject_id={quote(subject_id)}")

        output = mysql_command(
            self.mysql_container,
            f"USE `{self.mysql_database}`;\n"
            "SELECT t.review_task_id,t.snapshot_id,t.subject_type,t.subject_id,t.title,t.assigned_reviewer,t.state,t.lock_version,t.created_at "
            "FROM baseokb_review_tasks t "
            f"WHERE {' AND '.join(conditions)} ORDER BY t.subject_type,t.subject_id,t.review_task_id;",
            self.mysql_username,
            self.mysql_password,
        )
        columns = [
            "review_task_id", "snapshot_id", "subject_type", "subject_id", "title",
            "assigned_reviewer", "state", "lock_version", "created_at",
        ]
        parsed = review_rows(output)
        if parsed and parsed[0][0] == "review_task_id":
            parsed = parsed[1:]
        rows = [dict(zip(columns, row)) for row in parsed]
        for row in rows:
            if row["subject_type"] == "scenario_proposal":
                row["review_subject"] = {
                    "type": "scenario_proposal",
                    "proposal_id": row["subject_id"],
                }
        limit, offset = limit_offset(params)
        return paginate(rows, limit, offset)

    def scenario_proposals(self, params: dict) -> dict:
        conditions = [f"source_snapshot_id={quote(self.snapshot_id)}"]
        status = params.get("status", [""])[0]
        if status:
            conditions.append(f"status={quote(status)}")
        output = mysql_command(
            self.mysql_container,
            f"USE `{self.mysql_database}`;\n"
            "SELECT proposal_id,source_snapshot_id,base_scenario_id,scenario_id,name,description,involved_types,relation_ids,origin,status,validation_status,validation_errors,created_by,created_at,lock_version "
            "FROM baseokb_scenario_proposals "
            f"WHERE {' AND '.join(conditions)} ORDER BY proposal_id DESC;",
            self.mysql_username,
            self.mysql_password,
        )
        columns = [
            "proposal_id", "source_snapshot_id", "base_scenario_id", "scenario_id", "name",
            "description", "involved_types", "relation_ids", "origin", "status",
            "validation_status", "validation_errors", "created_by", "created_at", "lock_version",
        ]
        parsed = review_rows(output)
        if parsed and parsed[0][0] == "proposal_id":
            parsed = parsed[1:]
        rows = []
        for row in parsed:
            item = dict(zip(columns, row))
            item["involved_types"] = item["involved_types"].split("|") if item["involved_types"] else []
            item["relation_ids"] = item["relation_ids"].split("|") if item["relation_ids"] else []
            item["validation_errors"] = json.loads(item["validation_errors"])
            rows.append(item)
        limit, offset = limit_offset(params)
        return paginate(rows, limit, offset)

    def llm_status(self) -> dict:
        client = LlmClient()
        return {
            "available": client.available(),
            "model": client.model if client.available() else "",
            "prompt_version": "baseokb-scenario-proposal-v1",
        }

    def llm_generations(self, params: dict) -> dict:
        conditions = [f"g.snapshot_id={quote(self.snapshot_id)}"]
        proposal_id = params.get("proposal_id", [""])[0]
        if proposal_id:
            conditions.append(f"g.proposal_id={quote(proposal_id)}")
        output = mysql_command(
            self.mysql_container,
            f"USE `{self.mysql_database}`;\n"
            "SELECT g.generation_id,g.actor,g.prompt_version,g.model,g.context_sha256,g.output_sha256,"
            "g.proposal_id,g.total_tokens,g.prompt_tokens,g.completion_tokens,g.error,g.created_at,g.output,"
            "m.role,m.content "
            "FROM baseokb_llm_generations g "
            "LEFT JOIN baseokb_llm_generation_messages m USING (generation_id) "
            f"WHERE {' AND '.join(conditions)} "
            "ORDER BY g.generation_id DESC,m.message_id;",
            self.mysql_username,
            self.mysql_password,
        )
        columns = [
            "generation_id", "actor", "prompt_version", "model", "context_sha256",
            "output_sha256", "proposal_id", "total_tokens", "prompt_tokens",
            "completion_tokens", "error", "created_at", "output", "message_role", "message_content",
        ]
        parsed = review_rows(output)
        if parsed and parsed[0][0] == "generation_id":
            parsed = parsed[1:]
        generations: dict[int, dict] = {}
        for row in parsed:
            item = dict(zip(columns, row))
            generation_id = int(item["generation_id"])
            generation = generations.setdefault(generation_id, {
                "generation_id": generation_id,
                "actor": item["actor"],
                "prompt_version": item["prompt_version"],
                "model": item["model"],
                "context_sha256": item["context_sha256"],
                "output_sha256": item["output_sha256"],
                "proposal_id": int(item["proposal_id"]) if item["proposal_id"] not in (None, "", "NULL") else None,
                "total_tokens": int(item["total_tokens"]) if item["total_tokens"] not in (None, "", "NULL") else None,
                "prompt_tokens": int(item["prompt_tokens"]) if item["prompt_tokens"] not in (None, "", "NULL") else None,
                "completion_tokens": int(item["completion_tokens"]) if item["completion_tokens"] not in (None, "", "NULL") else None,
                "error": item["error"] if item["error"] != "NULL" else "",
                "created_at": item["created_at"],
                "messages": [],
                "output": item["output"] if item["output"] != "NULL" else "",
            })
            if item["message_role"] not in (None, "", "NULL"):
                generation["messages"].append({
                    "role": item["message_role"],
                    "content": item["message_content"],
                })
            if item["message_role"] == "assistant":
                generation["output"] = item["message_content"]
        return {"rows": list(generations.values()), "total": len(generations)}

    def review_statistics(self) -> dict:
        output = mysql_command(
            self.mysql_container,
            f"USE `{self.mysql_database}`;\n"
            "SELECT state, COUNT(*) FROM baseokb_review_tasks "
            f"WHERE snapshot_id={quote(self.snapshot_id)} GROUP BY state ORDER BY state;",
            self.mysql_username,
            self.mysql_password,
        )
        counts = {"pending": 0, "in_review": 0, "approved": 0, "rejected": 0, "blocked": 0, "skipped": 0}
        for row in review_rows(output):
            if row[0] != "state":
                counts[row[0]] = int(row[1])
        return {
            **counts,
            "tasks": sum(counts.values()),
            "families": len(self.repo.families),
            "unreviewed": len(self.repo.families) - sum(counts.values()),
        }

    def import_history(self) -> list[dict]:
        output = mysql_command(
            self.mysql_container,
            f"USE `{self.mysql_database}`;\n"
            "SELECT snapshot_id,model_version,status,importer_version,imported_at,created_at "
            "FROM baseokb_import_snapshots ORDER BY created_at DESC;",
            self.mysql_username,
            self.mysql_password,
        )
        columns = ["snapshot_id", "model_version", "status", "importer_version", "imported_at", "created_at"]
        parsed = review_rows(output)
        if parsed and parsed[0][0] == "snapshot_id":
            parsed = parsed[1:]
        return [dict(zip(columns, row)) for row in parsed]

    def export_manifest(self, export_id: str) -> dict:
        path = self.export_file_path(export_id, "manifest.json")
        return json.loads(path.read_text(encoding="utf-8"))

    def export_file_path(self, export_id: str, file_name: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9._-]+", export_id):
            raise ValueError("invalid export id")
        if file_name not in EXPORT_FILE_NAMES:
            raise ValueError("unsupported export file")
        path = (baseokb_export.EXPORT_ROOT / export_id / file_name).resolve()
        if baseokb_export.EXPORT_ROOT.resolve() not in path.parents:
            raise ValueError("export file outside export root")
        if not path.is_file():
            raise FileNotFoundError("export file not found")
        return path

    def export_file(self, export_id: str, file_name: str) -> tuple[bytes, str]:
        path = self.export_file_path(export_id, file_name)
        content_type = "application/json" if file_name.endswith(".json") else "text/csv; charset=utf-8"
        return path.read_bytes(), content_type

    def send_export_error(self, exc: Exception):
        status = 404 if isinstance(exc, FileNotFoundError) else 400
        self.send_json({"error": str(exc)}, status=status)

    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        try:
            if parsed.path == "/healthz":
                self.send_json({"status": "ok", "service": "baseokb", "mode": self.repo.mode})
            elif parsed.path == "/api/baseokb/v1/types":
                rows = filter_types(self.repo, params)
                limit, offset = limit_offset(params)
                self.send_json(paginate(rows, limit, offset))
            elif parsed.path == "/api/baseokb/v1/rules":
                rows = filter_rules(self.repo, params)
                limit, offset = limit_offset(params)
                self.send_json(paginate(rows, limit, offset))
            elif parsed.path == "/api/baseokb/v1/families":
                rows = filter_families(self.repo, params)
                limit, offset = limit_offset(params)
                self.send_json(paginate(rows, limit, offset))
            elif parsed.path == "/api/baseokb/v1/scenarios":
                rows = filter_scenarios(self.repo, params)
                limit, offset = limit_offset(params)
                self.send_json(paginate(rows, limit, offset))
            elif parsed.path == "/api/baseokb/v1/relations":
                rows = filter_relations(self.repo, params)
                limit, offset = limit_offset(params)
                self.send_json(paginate(rows, limit, offset))
            elif parsed.path == "/api/baseokb/v1/reviewers":
                self.send_json({"rows": self.reviewers})
            elif parsed.path == "/api/baseokb/v1/reviews/tasks":
                self.send_json(self.review_tasks(params))
            elif parsed.path == "/api/baseokb/v1/scenario-proposals":
                self.send_json(self.scenario_proposals(params))
            elif parsed.path == "/api/baseokb/v1/llm/status":
                self.send_json(self.llm_status())
            elif parsed.path == "/api/baseokb/v1/llm/generations":
                self.send_json(self.llm_generations(params))
            elif parsed.path == "/api/baseokb/v1/review-statistics":
                self.send_json(self.review_statistics())
            elif parsed.path == "/api/baseokb/v1/import-history":
                self.send_json({"rows": self.import_history()})
            elif parsed.path.startswith("/api/baseokb/v1/exports/"):
                parts = parsed.path[len("/api/baseokb/v1/exports/"):].split("/")
                if len(parts) != 2:
                    self.send_error(404, "not found")
                    return
                try:
                    body, content_type = self.export_file(parts[0], parts[1])
                except (ValueError, FileNotFoundError) as exc:
                    self.send_export_error(exc)
                else:
                    self.send_bytes(body, content_type, parts[1])
            elif parsed.path.startswith("/api/baseokb/v1/export-manifest/"):
                export_id = parsed.path[len("/api/baseokb/v1/export-manifest/"):]
                try:
                    self.send_json(self.export_manifest(export_id))
                except (ValueError, FileNotFoundError) as exc:
                    self.send_export_error(exc)
            elif parsed.path == "/api/baseokb/v1/reviews/events":
                subject_type = params.get("subject_type", [""])[0]
                subject_id = params.get("subject_id", [""])[0]
                if subject_type != "family" or not subject_id:
                    self.send_json({"error": "subject_type and subject_id are required"}, status=400)
                    return
                self.send_json(self.review_events(subject_type, subject_id))
            elif parsed.path == "/api/baseokb/v1/overview":
                self.send_json({
                    "status": "l2_draft_v0.1",
                    "evidence_basis": "expert_hypothesis",
                    "incident_support_count": 0,
                    "types": len(self.repo.types),
                    "rules": len(self.repo.rules),
                    "scenarios": len(self.repo.scenarios),
                    "relations": len(self.repo.relations),
                    "trigger_relations": sum(row["relation_type"] == "trigger" for row in self.repo.relations),
                    "object_cross_domain": sum(row["propagation_kind"] == "object_cross_domain" for row in self.repo.relations),
                    "authority": [
                        "UnifiedInfraBaseOKB/model/*.json",
                        "UnifiedInfraBaseOKB/generated/review/l2_type_draft.csv",
                        "UnifiedInfraBaseOKB/generated/review/l2_alert_lineage.csv",
                    ],
                    "verified_by_real_incidents": False,
                })
            elif parsed.path == "/" or parsed.path == "/index.html":
                self.send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            else:
                self.send_error(404, "not found")
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=500)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path != "/api/baseokb/v1/reviews":
                self.send_error(404, "not found")
                return
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            required = {"subject_type", "subject_id", "actor", "idempotency_key"}
            if not required.issubset(payload):
                self.send_json({"error": "missing required fields"}, status=400)
                return
            if payload.get("action", "create") != "export" and payload["actor"] not in self.reviewers:
                self.send_json({"error": "actor is not in reviewer whitelist"}, status=403)
                return

            command = payload.get("action", "create")
            if command == "scenario-proposal":
                if payload.get("actor") not in self.reviewers:
                    self.send_json({"error": "actor is not in reviewer whitelist"}, status=403)
                    return
                result = save_proposal(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    payload,
                    payload["actor"],
                    self.mysql_username,
                    self.mysql_password,
                )
                self.send_json(result, status=200)
                return
            elif command == "update-scenario-proposal":
                if payload.get("proposal_id") is None or payload.get("expected_lock_version") is None:
                    self.send_json({"error": "proposal_id and expected_lock_version are required"}, status=400)
                    return
                result = update_proposal(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    int(payload["proposal_id"]),
                    payload,
                    payload["actor"],
                    int(payload["expected_lock_version"]),
                    self.mysql_username,
                    self.mysql_password,
                )
                self.send_json(result, status=200)
                return
            elif command == "generate-scenario-proposal":
                if not payload.get("request"):
                    self.send_json({"error": "request is required"}, status=400)
                    return
                result = generate_proposal(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    payload["request"],
                    payload.get("current_draft"),
                    payload["actor"],
                    self.mysql_username,
                    self.mysql_password,
                )
                self.send_json(result, status=200)
                return
            elif command == "merge-scenario-proposals":
                result = merge_approved_proposals(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    self.mysql_username,
                    self.mysql_password,
                )
                self.send_json(result, status=200)
                return
            elif command == "submit-scenario-proposal":
                if not payload.get("assigned_reviewer"):
                    self.send_json({"error": "assigned_reviewer is required"}, status=400)
                    return
                if payload["assigned_reviewer"] not in self.reviewers:
                    self.send_json({"error": "assigned reviewer is not in whitelist"}, status=403)
                    return
                if payload.get("proposal_id") is None or payload.get("expected_lock_version") is None:
                    self.send_json({"error": "proposal_id and expected_lock_version are required"}, status=400)
                    return
                if not payload.get("idempotency_key"):
                    self.send_json({"error": "idempotency_key is required"}, status=400)
                    return
                proposal_result = submit_proposal(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    int(payload["proposal_id"]),
                    payload["assigned_reviewer"],
                    payload["actor"],
                    int(payload["expected_lock_version"]),
                    self.mysql_username,
                    self.mysql_password,
                )
                idempotent_review = existing_event(
                    self.mysql_container,
                    self.mysql_database,
                    payload["idempotency_key"],
                    self.mysql_username,
                    self.mysql_password,
                )
                if idempotent_review is not None:
                    result = {
                        "status": "already_exists",
                        "proposal_id": int(payload["proposal_id"]),
                        "proposal_status": "in_review",
                        "review": idempotent_review,
                    }
                    self.send_json(result, status=200)
                    return
                review_result = create_task(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    "scenario_proposal",
                    str(payload["proposal_id"]),
                    payload["assigned_reviewer"],
                    payload["actor"],
                    payload["idempotency_key"],
                    self.mysql_username,
                    self.mysql_password,
                )
                result = {**proposal_result, "review": review_result}
                self.send_json(result, status=200)
                return
            elif command == "create":
                if not payload.get("assigned_reviewer"):
                    self.send_json({"error": "assigned_reviewer is required"}, status=400)
                    return
                if payload["assigned_reviewer"] not in self.reviewers:
                    self.send_json({"error": "assigned reviewer is not in whitelist"}, status=403)
                    return
                result = create_task(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    payload["subject_type"],
                    payload["subject_id"],
                    payload["assigned_reviewer"],
                    payload["actor"],
                    payload["idempotency_key"],
                    self.mysql_username,
                    self.mysql_password,
                )
            elif command == "transition":
                if not payload.get("event_type") or payload.get("expected_lock_version") is None:
                    self.send_json({"error": "event_type and expected_lock_version are required"}, status=400)
                    return
                if payload["event_type"] in ("rejected", "blocked", "reopened") and not payload.get("rationale"):
                    self.send_json({"error": "rationale is required for rejected, blocked, and reopened"}, status=400)
                    return
                result = transition(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    payload["subject_type"],
                    payload["subject_id"],
                    payload["event_type"],
                    payload["actor"],
                    payload.get("rationale", ""),
                    payload.get("evidence_refs", ""),
                    int(payload["expected_lock_version"]),
                    payload["idempotency_key"],
                    self.mysql_username,
                    self.mysql_password,
                )
            elif command == "replay":
                result = replay(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    self.mysql_username,
                    self.mysql_password,
                )
            elif command == "export":
                event_head = current_event_head(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    self.mysql_username,
                    self.mysql_password,
                )
                result = run_export(
                    self.mysql_container,
                    self.mysql_database,
                    self.snapshot_id,
                    f"{self.snapshot_id}-review-{event_head}",
                    self.mysql_username,
                    self.mysql_password,
                )
                result["download_base"] = f"/api/baseokb/v1/exports/{result.get('export_id')}"
            else:
                self.send_json({"error": f"unsupported action: {command}"}, status=400)
                return
            self.send_json(result, status=200)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, status=400)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=500)

    def send_json(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body: bytes, content_type: str, filename: str):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, content_type: str):
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print("baseokb-server", fmt % args)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.getenv("BASEOKB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("BASEOKB_PORT", "18091")))
    parser.add_argument("--mysql-container", default=os.getenv("BASEOKB_MYSQL_CONTAINER", "mysql_docker-mysql_1"))
    parser.add_argument("--mysql-dsn", default=os.getenv("BASEOKB_MYSQL_DSN", "root:@tcp(127.0.0.1:3306)/baseokb"))
    parser.add_argument("--snapshot-id", default=os.getenv("BASEOKB_SNAPSHOT_ID", "baseokb-l2-draft-v0.1-20261208"))
    parser.add_argument("--mode", choices=("mysql", "local-authority"), default=os.getenv("BASEOKB_MODE", "mysql"))
    parser.add_argument("--reviewers", default=os.getenv("BASEOKB_REVIEWERS", ",".join(DEFAULT_REVIEWERS)))
    args = parser.parse_args()

    username, password, database = parse_review_dsn(args.mysql_dsn)
    Handler.mysql_container = args.mysql_container
    Handler.mysql_database = database
    Handler.mysql_username = username
    Handler.mysql_password = password
    Handler.snapshot_id = args.snapshot_id
    Handler.reviewers = [name.strip() for name in args.reviewers.split(",") if name.strip()]

    repository = Repository(
        mode=args.mode,
        container=args.mysql_container,
        database=database,
        username=username,
        password=password,
        snapshot_id=args.snapshot_id,
    ).load()
    Handler.repo = repository
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"BaseOKB management server listening on http://{args.host}:{args.port}")
    print(f"types={len(repository.types)} rules={len(repository.rules)} relations={len(repository.relations)} scenarios={len(repository.scenarios)}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
