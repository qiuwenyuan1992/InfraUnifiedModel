#!/usr/bin/env python3
"""Manage append-only BaseOKB review workflow state in MySQL."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONTAINER = "mysql_docker-mysql_1"
DEFAULT_DATABASE = "baseokb"
DEFAULT_DSN = "root:@tcp(127.0.0.1:3306)/baseokb"

SUBJECT_TABLES = {
    "family": "baseokb_families",
    "candidate": "baseokb_candidates",
    "l2_type": "baseokb_l2_types",
    "relation": "baseokb_relations",
    "scenario": "baseokb_scenarios",
    "scenario_proposal": "baseokb_scenario_proposals",
    "cross_domain_judgment": "baseokb_cross_domain_judgments",
}

SUBJECT_KEYS = {
    "family": "family_type",
    "candidate": "candidate_fault_type",
    "l2_type": "l2_type",
    "relation": "relation_id",
    "scenario": "scenario_id",
    "cross_domain_judgment": "relation_id",
}


def parse_dsn(dsn: str) -> tuple[str, str, str]:
    if "@tcp(" not in dsn:
        raise ValueError("DSN must look like user:password@tcp(host:port)/database")
    credentials, _ = dsn.split("@tcp(", 1)
    username, password = credentials.split(":", 1)
    return username, password, dsn.rsplit("/", 1)[-1]


def quote(value: object | None) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    return "'" + text.replace("\\", "\\\\").replace("'", "''").replace("\r", "\\r").replace("\n", "\\n") + "'"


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


def rows(output: str) -> list[list[str]]:
    lines = [line for line in output.splitlines() if line]
    if not lines:
        return []
    parsed = [line.split("\t") for line in lines]
    if parsed[0] == ["review_event_id", "snapshot_id", "subject_type", "subject_id", "event_type", "old_state", "new_state", "actor", "rationale", "evidence_refs", "idempotency_key", "previous_event_hash", "event_hash"]:
        return parsed[1:]
    if parsed[0] == ["subject_type", "subject_id", "current_state", "reviewed_by", "review_round", "initial_review_status", "review_event_head"]:
        return parsed[1:]
    if parsed[0] == ["subject_type", "subject_id", "state", "lock_version"]:
        return parsed[1:]
    if parsed[0] in (["review_task_id", "assigned_reviewer", "state", "lock_version"], ["review_event_id", "review_task_id", "event_type", "new_state", "event_hash"], ["from_state", "to_state"], ["event_hash"]):
        return parsed[1:]
    if parsed[0] == ["review_event_id", "review_task_id", "snapshot_id", "subject_type", "subject_id", "event_type", "new_state", "event_hash"]:
        return parsed[1:]
    if parsed[0] == ["review_event_id", "event_type", "old_state", "new_state", "actor", "rationale", "evidence_refs", "created_at"]:
        return parsed[1:]
    if parsed[0] == ["state", "COUNT(*)"]:
        return parsed[1:]
    if parsed[0] == ["snapshot_id", "model_version", "status", "importer_version", "imported_at", "created_at"]:
        return parsed[1:]
    if parsed[0] == ["proposal_id", "source_snapshot_id", "base_scenario_id", "scenario_id", "name", "description", "involved_types", "relation_ids", "origin", "status", "validation_status", "validation_errors", "created_by", "created_at", "lock_version"]:
        return parsed[1:]
    if parsed[0] == ["review_task_id", "snapshot_id", "subject_type", "subject_id", "title", "assigned_reviewer", "state", "lock_version", "created_at"]:
        return parsed[1:]
    return parsed


def one(output: str) -> list[str] | None:
    parsed = rows(output)
    return parsed[0] if parsed else None


def event_hash(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def ensure_subject(
    container: str,
    database: str,
    snapshot_id: str,
    subject_type: str,
    subject_id: str,
    username: str,
    password: str,
) -> dict:
    if subject_type not in SUBJECT_TABLES:
        raise RuntimeError(f"unsupported subject_type: {subject_type}")
    table = SUBJECT_TABLES[subject_type]
    key = SUBJECT_KEYS[subject_type]
    if subject_type == "family":
        columns = "family_name, review_status"
    elif subject_type == "scenario_proposal":
        columns = "name, validation_status"
    else:
        columns = key
    if subject_type == "scenario_proposal":
        try:
            proposal_id = int(subject_id)
        except ValueError as error:
            raise ValueError("scenario proposal subject_id must be an integer") from error
        subject_condition = f"proposal_id={proposal_id}"
    else:
        subject_condition = f"{key}={quote(subject_id)}"
    output = mysql(
        container,
        database,
        f"SELECT {columns} FROM {table} WHERE source_snapshot_id={quote(snapshot_id)} AND {subject_condition};"
        if subject_type == "scenario_proposal"
        else f"SELECT {columns} FROM {table} WHERE snapshot_id={quote(snapshot_id)} AND {key}={quote(subject_id)};",
        username,
        password,
    )
    record = one(output)
    if record is None:
        raise ValueError(f"subject not found: {subject_type} {subject_id}")
    if subject_type == "family":
        return {"title": record[0], "initial_review_status": record[1]}
    if subject_type == "scenario_proposal":
        return {"title": record[0], "initial_review_status": record[1]}
    return {"title": subject_id, "initial_review_status": "pending"}


def find_task(
    container: str,
    database: str,
    snapshot_id: str,
    subject_type: str,
    subject_id: str,
    username: str,
    password: str,
) -> dict | None:
    output = mysql(
        container,
        database,
        "SELECT review_task_id, assigned_reviewer, state, lock_version FROM baseokb_review_tasks "
        f"WHERE snapshot_id={quote(snapshot_id)} AND subject_type={quote(subject_type)} AND subject_id={quote(subject_id)};",
        username,
        password,
    )
    record = one(output)
    if record is None:
        return None
    return {
        "review_task_id": int(record[0]),
        "assigned_reviewer": record[1],
        "state": record[2],
        "lock_version": int(record[3]),
    }


def existing_event(
    container: str,
    database: str,
    idempotency_key: str,
    username: str,
    password: str,
) -> dict | None:
    output = mysql(
        container,
        database,
        "SELECT e.review_event_id, e.review_task_id, t.snapshot_id, t.subject_type, t.subject_id, e.event_type, e.new_state, e.event_hash "
        "FROM baseokb_review_events e JOIN baseokb_review_tasks t USING (review_task_id) "
        f"WHERE idempotency_key={quote(idempotency_key)};",
        username,
        password,
    )
    record = one(output)
    if record is None:
        return None
    return {
        "review_event_id": int(record[0]),
        "review_task_id": int(record[1]),
        "snapshot_id": record[2],
        "subject_type": record[3],
        "subject_id": record[4],
        "event_type": record[5],
        "new_state": record[6],
        "event_hash": record[7],
    }


def ensure_idempotent(
    existing: dict | None,
    snapshot_id: str,
    subject_type: str,
    subject_id: str,
    event_type: str,
) -> dict | None:
    if existing is None:
        return None
    if (
        existing["snapshot_id"] != snapshot_id
        or existing["subject_type"] != subject_type
        or existing["subject_id"] != subject_id
        or existing["event_type"] != event_type
    ):
        raise RuntimeError("idempotency_key_conflict")
    return {"status": "already_exists", **existing}


def create_task(
    container: str,
    database: str,
    snapshot_id: str,
    subject_type: str,
    subject_id: str,
    assigned_reviewer: str,
    actor: str,
    idempotency_key: str,
    username: str,
    password: str,
) -> dict:
    existing = existing_event(container, database, idempotency_key, username, password)
    idempotent = ensure_idempotent(existing, snapshot_id, subject_type, subject_id, "created")
    if idempotent is not None:
        return idempotent
    if find_task(container, database, snapshot_id, subject_type, subject_id, username, password) is not None:
        raise RuntimeError("review task already exists")
    subject = ensure_subject(container, database, snapshot_id, subject_type, subject_id, username, password)
    hash_payload = {
        "snapshot_id": snapshot_id,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "event_type": "created",
        "old_state": None,
        "new_state": "pending",
        "actor": actor,
        "rationale": "create review task",
        "evidence_refs": "",
        "idempotency_key": idempotency_key,
        "previous_event_hash": None,
    }
    current_event_hash = event_hash(hash_payload)
    statements = [
        "START TRANSACTION;",
        "INSERT INTO baseokb_review_tasks(snapshot_id, subject_type, subject_id, title, assigned_reviewer, state) "
        f"VALUES ({quote(snapshot_id)}, {quote(subject_type)}, {quote(subject_id)}, {quote(subject['title'])}, {quote(assigned_reviewer)}, 'pending');",
        "SET @review_task_id = LAST_INSERT_ID();",
        "INSERT INTO baseokb_review_events(review_task_id, event_type, old_state, new_state, actor, rationale, evidence_refs, idempotency_key, previous_event_hash, event_hash) "
        "VALUES (@review_task_id, 'created', NULL, 'pending', "
        f"{quote(actor)}, 'create review task', '', {quote(idempotency_key)}, NULL, {quote(current_event_hash)});",
        "SET @review_event_id = LAST_INSERT_ID();",
        "INSERT INTO baseokb_review_states(snapshot_id, subject_type, subject_id, current_state, initial_review_status, review_event_head) "
        f"VALUES ({quote(snapshot_id)}, {quote(subject_type)}, {quote(subject_id)}, 'pending', {quote(subject['initial_review_status'])}, @review_event_id);",
        "COMMIT;",
    ]
    mysql(container, database, "\n".join(statements), username, password)
    return {
        "status": "created",
        "snapshot_id": snapshot_id,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "assigned_reviewer": assigned_reviewer,
        "state": "pending",
    }


def transition(
    container: str,
    database: str,
    snapshot_id: str,
    subject_type: str,
    subject_id: str,
    event_type: str,
    actor: str,
    rationale: str,
    evidence_refs: str,
    expected_lock_version: int,
    idempotency_key: str,
    username: str,
    password: str,
) -> dict:
    existing = existing_event(container, database, idempotency_key, username, password)
    idempotent = ensure_idempotent(existing, snapshot_id, subject_type, subject_id, event_type)
    if idempotent is not None:
        return idempotent
    task = find_task(container, database, snapshot_id, subject_type, subject_id, username, password)
    if task is None:
        raise RuntimeError("review task not found")
    if task["lock_version"] != expected_lock_version:
        raise RuntimeError("review task lock version mismatch")

    output = mysql(
        container,
        database,
        "SELECT from_state, to_state FROM baseokb_review_transitions "
        f"WHERE from_state={quote(task['state'])} AND event_type={quote(event_type)};",
        username,
        password,
    )
    transition_row = one(output)
    if transition_row is None:
        raise RuntimeError(f"invalid transition: {task['state']} + {event_type}")
    new_state = transition_row[1]

    last_output = mysql(
        container,
        database,
        "SELECT event_hash FROM baseokb_review_events "
        f"WHERE review_task_id={task['review_task_id']} ORDER BY review_event_id DESC LIMIT 1;",
        username,
        password,
    )
    last_hash = one(last_output)
    previous_event_hash = last_hash[0] if last_hash else None
    current_event_hash = event_hash({
        "snapshot_id": snapshot_id,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "event_type": event_type,
        "old_state": task["state"],
        "new_state": new_state,
        "actor": actor,
        "rationale": rationale,
        "evidence_refs": evidence_refs,
        "idempotency_key": idempotency_key,
        "previous_event_hash": previous_event_hash,
    })
    statements = [
        "START TRANSACTION;",
        "CALL baseokb_assert_review_transition("
        f"{task['review_task_id']}, {quote(task['state'])}, {expected_lock_version});",
        "UPDATE baseokb_review_tasks SET state=" + quote(new_state) + ", lock_version=lock_version+1 "
        f"WHERE review_task_id={task['review_task_id']} AND lock_version={expected_lock_version};",
        "SET @task_rows = ROW_COUNT();",
        "CALL baseokb_assert_one_affected_row(@task_rows);",
        "INSERT INTO baseokb_review_events(review_task_id, event_type, old_state, new_state, actor, rationale, evidence_refs, idempotency_key, previous_event_hash, event_hash) "
        f"VALUES ({task['review_task_id']}, {quote(event_type)}, {quote(task['state'])}, {quote(new_state)}, {quote(actor)}, {quote(rationale)}, {quote(evidence_refs)}, {quote(idempotency_key)}, {quote(previous_event_hash)}, {quote(current_event_hash)});",
        "SET @review_event_id = LAST_INSERT_ID();",
        "UPDATE baseokb_review_states SET current_state=" + quote(new_state) + ", reviewed_by=" + quote(actor) + ", reviewed_at=NOW(), lock_version=lock_version+1, review_event_head=@review_event_id "
        f"WHERE snapshot_id={quote(snapshot_id)} AND subject_type={quote(subject_type)} AND subject_id={quote(subject_id)} AND lock_version={expected_lock_version};",
        "SET @state_rows = ROW_COUNT();",
        "CALL baseokb_assert_one_affected_row(@state_rows);",
        "COMMIT;",
    ]
    mysql(container, database, "\n".join(statements), username, password)
    return {
        "status": "transitioned",
        "snapshot_id": snapshot_id,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "old_state": task["state"],
        "new_state": new_state,
        "lock_version": expected_lock_version + 1,
    }


def replay(
    container: str,
    database: str,
    snapshot_id: str,
    username: str,
    password: str,
) -> dict:
    event_output = mysql(
        container,
        database,
        "SELECT e.review_event_id, t.snapshot_id, t.subject_type, t.subject_id, e.event_type, e.old_state, e.new_state, e.actor, e.rationale, e.evidence_refs, e.idempotency_key, e.previous_event_hash, e.event_hash "
        "FROM baseokb_review_events e JOIN baseokb_review_tasks t USING (review_task_id) "
        f"WHERE t.snapshot_id={quote(snapshot_id)} ORDER BY e.review_event_id;",
        username,
        password,
    )
    event_rows = rows(event_output)
    state_output = mysql(
        container,
        database,
        "SELECT subject_type, subject_id, current_state, reviewed_by, review_round, initial_review_status, review_event_head "
        f"FROM baseokb_review_states WHERE snapshot_id={quote(snapshot_id)} ORDER BY subject_type, subject_id;",
        username,
        password,
    )
    state_rows = rows(state_output)
    task_output = mysql(
        container,
        database,
        "SELECT subject_type, subject_id, state, lock_version FROM baseokb_review_tasks "
        f"WHERE snapshot_id={quote(snapshot_id)} ORDER BY subject_type, subject_id;",
        username,
        password,
    )
    task_rows = rows(task_output)
    if task_rows and task_rows[0][0] == "subject_type":
        task_rows = task_rows[1:]
    derived: dict[tuple[str, str], dict] = {}
    errors: list[str] = []
    last_by_subject: dict[tuple[str, str], dict] = {}
    for row in event_rows:
        if len(row) != 13:
            errors.append(f"invalid event row shape: {row}")
            continue
        (
            event_id, _, subject_type, subject_id, event_type, old_state, new_state,
            actor, rationale, evidence_refs, idempotency_key, previous_event_hash, current_hash,
        ) = row
        expected_hash = event_hash({
            "snapshot_id": snapshot_id,
            "subject_type": subject_type,
            "subject_id": subject_id,
            "event_type": event_type,
            "old_state": old_state if old_state != "NULL" else None,
            "new_state": new_state,
            "actor": actor,
            "rationale": rationale,
            "evidence_refs": evidence_refs,
            "idempotency_key": idempotency_key,
            "previous_event_hash": previous_event_hash if previous_event_hash != "NULL" else None,
        })
        if current_hash != expected_hash:
            errors.append(f"event hash mismatch: {event_id}")
        key = (subject_type, subject_id)
        previous = last_by_subject.get(key)
        if previous is not None:
            if previous_event_hash != previous["event_hash"]:
                errors.append(f"event chain hash mismatch: {event_id}")
            if old_state != previous["new_state"]:
                errors.append(f"event state chain mismatch: {event_id}")
        elif old_state != "NULL":
            errors.append(f"initial event has old_state: {event_id}")
        last_by_subject[key] = {"event_hash": current_hash, "new_state": new_state}
        if key not in derived:
            derived[key] = {"current_state": new_state, "review_event_head": int(event_id), "reviewed_by": actor}
        else:
            derived[key]["current_state"] = new_state
            derived[key]["review_event_head"] = int(event_id)
            derived[key]["reviewed_by"] = actor
    stored = {
        (row[0], row[1]): {
            "current_state": row[2],
            "reviewed_by": row[3],
            "review_round": int(row[4]),
            "initial_review_status": row[5],
            "review_event_head": int(row[6]),
        }
        for row in state_rows
    }
    for key, expected in derived.items():
        actual = stored.get(key)
        if actual is None:
            errors.append(f"missing review state: {key}")
        elif actual["current_state"] != expected["current_state"] or actual["review_event_head"] != expected["review_event_head"]:
            errors.append(f"review state mismatch: {key}")
    for key in stored.keys() - derived.keys():
        errors.append(f"extra review state: {key}")
    for task in task_rows:
        key = (task[0], task[1])
        expected = derived.get(key)
        if expected is None:
            errors.append(f"review task has no events: {key}")
        elif task[2] != expected["current_state"] or int(task[3]) <= 0:
            errors.append(f"review task state mismatch: {key}")
    if len(task_rows) != len(derived):
        errors.append(f"review task count mismatch: expected {len(derived)}, got {len(task_rows)}")
    for key, state in stored.items():
        expected = derived.get(key)
        if expected and state["review_event_head"] != expected["review_event_head"]:
            errors.append(f"review event head mismatch: {key}")
    return {
        "snapshot_id": snapshot_id,
        "events": len(event_rows),
        "states": len(stored),
        "valid": not errors,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--container", default=os.getenv("BASEOKB_MYSQL_CONTAINER", DEFAULT_CONTAINER))
    parser.add_argument("--database", default=os.getenv("BASEOKB_MYSQL_DATABASE", DEFAULT_DATABASE))
    parser.add_argument("--dsn", default=os.getenv("BASEOKB_MYSQL_DSN", DEFAULT_DSN))
    parser.add_argument("--snapshot-id", required=True)
    parser.add_argument("command", choices=["create", "transition", "replay"])
    parser.add_argument("--subject-type", choices=sorted(SUBJECT_TABLES))
    parser.add_argument("--subject-id")
    parser.add_argument("--assigned-reviewer")
    parser.add_argument("--actor")
    parser.add_argument("--event-type", choices=["started", "approved", "rejected", "blocked", "skipped", "reopened", "assigned"])
    parser.add_argument("--rationale", default="")
    parser.add_argument("--evidence-refs", default="")
    parser.add_argument("--expected-lock-version", type=int)
    parser.add_argument("--idempotency-key")
    args = parser.parse_args()

    username, password, dsn_database = parse_dsn(args.dsn)
    if args.database != dsn_database:
        raise RuntimeError("database name in --database and --dsn must match")

    if args.command == "replay":
        result = replay(args.container, args.database, args.snapshot_id, username, password)
    elif args.command == "create":
        if not (args.subject_type and args.subject_id and args.assigned_reviewer and args.actor and args.idempotency_key):
            raise RuntimeError("create requires subject-type, subject-id, assigned-reviewer, actor, idempotency-key")
        result = create_task(
            args.container, args.database, args.snapshot_id, args.subject_type, args.subject_id,
            args.assigned_reviewer, args.actor, args.idempotency_key, username, password,
        )
    else:
        if not (args.subject_type and args.subject_id and args.actor and args.event_type and args.expected_lock_version and args.idempotency_key):
            raise RuntimeError("transition requires subject-type, subject-id, actor, event-type, expected-lock-version, idempotency-key")
        result = transition(
            args.container, args.database, args.snapshot_id, args.subject_type, args.subject_id,
            args.event_type, args.actor, args.rationale, args.evidence_refs,
            args.expected_lock_version, args.idempotency_key, username, password,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
