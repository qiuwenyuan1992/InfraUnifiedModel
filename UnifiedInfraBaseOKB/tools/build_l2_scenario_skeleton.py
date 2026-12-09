#!/usr/bin/env python3
"""Validate and replay the first L2 scenario relation skeleton."""

import csv
import json
from collections import defaultdict, deque
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]
MODEL_DIR = MODULE / "model"
FIXTURE_DIR = MODULE / "fixtures"
REVIEW_DIR = MODULE / "generated/review"
ANNOTATION_TYPES = {
    "infra.observation.visibility_loss",
    "infra.observation.thermal_effect_pending",
}

ROOT_CAUSAL_RELATIONS = {"trigger"}
TRAVERSABLE_RELATIONS = {"trigger", "hierarchy", "aggregation", "same_event"}
ANNOTATION_RELATIONS = {"risk", "indicate", "protective", "mitigation", "recovery"}
ALLOWED_RELATIONS = TRAVERSABLE_RELATIONS | ANNOTATION_RELATIONS


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_l2_types():
    path = REVIEW_DIR / "l2_type_draft.csv"
    with path.open(encoding="utf-8") as source:
        return {row["l2_type"] for row in csv.DictReader(source)} | ANNOTATION_TYPES



def read_type_gaps():
    path = MODEL_DIR / "l2_type_gaps.json"
    if not path.exists():
        return set()
    return {gap["gap_type"] for gap in json.loads(path.read_text(encoding="utf-8"))["gaps"]}

def read_conditions():
    path = MODEL_DIR / "conditions.json"
    if not path.exists():
        return {}
    return {
        condition["condition_id"]: condition
        for condition in json.loads(path.read_text(encoding="utf-8"))["conditions"]
    }

def validate_cross_domain_judgments(relations):
    path = MODEL_DIR / "cross_domain_propagation_judgments.json"
    if not path.exists():
        return []
    judgments = json.loads(path.read_text(encoding="utf-8"))["judgments"]
    relation_ids = {relation["id"] for relation in relations}
    errors = []
    seen = set()
    allowed_kinds = {"object_cross_domain", "instance_dependent"}
    for judgment in judgments:
        relation_id = judgment["relation_id"]
        if relation_id in seen:
            errors.append(f"跨域传播裁决重复: {relation_id}")
        seen.add(relation_id)
        if relation_id not in relation_ids:
            errors.append(f"跨域传播裁决引用不存在关系: {relation_id}")
        if judgment["propagation_kind"] not in allowed_kinds:
            errors.append(f"跨域传播裁决类型非法: {relation_id} {judgment['propagation_kind']}")
        for field in ("from_object_domain", "to_object_domain", "review_basis"):
            if not judgment.get(field):
                errors.append(f"跨域传播裁决缺少 {field}: {relation_id}")
    return errors
def validate(types, type_gaps, conditions, scenarios, shared_relations, scenario_relations):
    errors = []
    scenario_ids = {scenario["scenario_id"] for scenario in scenarios["scenarios"]}
    if len(scenario_ids) != len(scenarios["scenarios"]):
        errors.append("scenario_id 重复")

    relation_ids = set()
    relation_keys = {}
    graph = defaultdict(list)
    reverse = defaultdict(list)
    for relation in shared_relations["relations"]:
        relation_id = relation["id"]
        if relation_id in relation_ids:
            errors.append(f"relation_id 重复: {relation_id}")
        relation_ids.add(relation_id)

        if relation["relation"] not in ALLOWED_RELATIONS:
            errors.append(f"非法 relation: {relation_id} {relation['relation']}")
        if relation["traversable"] != (relation["relation"] in TRAVERSABLE_RELATIONS):
            errors.append(f"traversable 与 relation 不一致: {relation_id}")
        for endpoint in (relation["from"], relation["to"]):
            if endpoint not in types:
                errors.append(f"relation 引用不存在的 L2 type: {relation_id} {endpoint}")
            if endpoint in type_gaps:
                errors.append(f"relation 不得引用未落地类型缺口: {relation_id} {endpoint}")
        for name in relation.get("conditions", {}):
            if name not in conditions:
                errors.append(f"relation 引用未注册 condition: {relation_id} {name}")
        if relation["from"] == relation["to"]:
            errors.append(f"relation 自环: {relation_id}")
        relation_key = (
            relation["from"], relation["to"], relation["relation"],
            tuple(sorted(relation.get("conditions", {}).items())),
        )
        if relation_key in relation_keys:
            relation_ids.add(relation_id)
            relation_ids.add(relation_keys[relation_key])
        else:
            relation_keys[relation_key] = relation_id
        if relation["traversable"]:
            graph[relation["from"]].append((relation["to"], relation_id))
            reverse[relation["to"]].append((relation["from"], relation_id))

    scenario_relation_keys = set()
    for relation in scenario_relations["relations"]:
        key = (relation["scenario_id"], relation["relation_id"])
        if key in scenario_relation_keys:
            errors.append(f"scenario relation 重复引用: {relation['relation_id']} {relation['scenario_id']}")
        scenario_relation_keys.add(key)
        if relation["relation_id"] not in relation_ids:
            errors.append(f"scenario relation 引用不存在的 shared relation: {relation['relation_id']}")
        if relation["scenario_id"] not in scenario_ids:
            errors.append(f"scenario relation 引用不存在的 scenario: {relation['relation_id']} {relation['scenario_id']}")

    for scenario in scenarios["scenarios"]:
        for endpoint in scenario["involved_types"]:
            if endpoint not in types:
                errors.append(f"scenario 引用不存在的 L2 type: {scenario['scenario_id']} {endpoint}")
        current_scenario_relations = [
            relation for relation in scenario_relations["relations"]
            if relation["scenario_id"] == scenario["scenario_id"]
        ]
        involved = set(scenario["involved_types"])
        shared_by_id = {relation["id"]: relation for relation in shared_relations["relations"]}
        for relation in current_scenario_relations:
            shared = shared_by_id[relation["relation_id"]]
            if shared["from"] not in involved or shared["to"] not in involved:
                errors.append(f"relation 超出 scenario 范围: {relation['relation_id']}")

    # Traversable graph must be acyclic.
    indegree = defaultdict(int)
    for source, targets in graph.items():
        for target, _ in targets:
            indegree[target] += 1
    queue = deque(node for node in graph if indegree[node] == 0)
    visited = set()
    while queue:
        node = queue.popleft()
        visited.add(node)
        for target, _ in graph[node]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    if len(visited) != len(graph):
        errors.append("traversable 关系图存在环")

    duplicated_relation_ids = relation_ids - set(relation_keys.values())
    if duplicated_relation_ids:
        errors.append("直接边重复定义: " + ", ".join(sorted(duplicated_relation_ids)))

    errors.extend(validate_cross_domain_judgments(shared_relations["relations"]))
    return errors, graph, reverse

def condition_result(value):
    if value is True or value == "true":
        return "passed"
    if value is False or value == "false":
        return "failed"
    return "unknown"

def relation_condition_results(relation, condition_context):
    return {
        name: condition_result(condition_context.get(name))
        for name in relation.get("conditions", {})
    }

def relation_conditions_pass(relation, condition_context):
    return all(
        result == "passed"
        for result in relation_condition_results(relation, condition_context).values()
    )

def fixture_condition_pass(fixture, relations, scenario_relations):
    observed_types = {observation["l2_type"] for observation in fixture["observations"]}
    context = fixture.get("conditions", {})
    failed_conditions = []
    unknown_conditions = []
    fixture_relation_ids = {
        relation["relation_id"] for relation in scenario_relations["relations"]
        if relation["scenario_id"] == fixture["scenario_id"]
    }
    for relation in relations:
        if relation["id"] not in fixture_relation_ids:
            continue
        if relation["from"] not in observed_types or relation["to"] not in observed_types:
            continue
        for name, result in relation_condition_results(relation, context).items():
            if result == "failed":
                failed_conditions.append(name)
            elif result == "unknown":
                unknown_conditions.append(name)
    return not failed_conditions and not unknown_conditions, sorted(set(failed_conditions)), sorted(set(unknown_conditions))


def traverse(start, graph):
    paths = []

    def walk(current, path):
        next_edges = graph.get(current, [])
        if not next_edges:
            if len(path) > 1:
                paths.append(path[:])
            return
        for target, relation_id in next_edges:
            if target in path:
                continue
            walk(target, path + [target])

    walk(start, [start])
    return paths


def replay_fixture(fixture, relations, graph, scenario_relations):
    observations = fixture["observations"]
    observed_types = {observation["l2_type"] for observation in observations}
    scenario_relations = [
        relation["relation_id"] for relation in scenario_relations["relations"]
        if relation["scenario_id"] == fixture["scenario_id"]
    ]
    potential_relations = [
        relation for relation in relations["relations"]
        if relation["id"] in scenario_relations
        if relation["from"] in observed_types and relation["to"] in observed_types
    ]
    condition_context = fixture.get("conditions", {})
    matched_relations = [
        relation for relation in potential_relations
        if relation_conditions_pass(relation, condition_context)
    ]
    traversed_relations = [
        relation for relation in matched_relations
        if relation["relation"] in ROOT_CAUSAL_RELATIONS and relation["traversable"]
    ]
    causal_candidates = [
        relation for relation in potential_relations
        if relation["relation"] in ROOT_CAUSAL_RELATIONS and relation["traversable"]
    ]
    annotation_relations = [
        relation for relation in matched_relations if not relation["traversable"]
    ]

    trigger_targets = {
        relation["to"] for relation in traversed_relations
    }
    explanatory_risk_targets = {
        relation["to"] for relation in matched_relations
        if relation["relation"] == "risk"
    }
    roots = observed_types - trigger_targets - explanatory_risk_targets - ANNOTATION_TYPES

    scenario_graph = defaultdict(list)
    for relation in traversed_relations:
        scenario_graph[relation["from"]].append((relation["to"], relation["id"]))
    paths = []
    for root in roots:
        for path in traverse(root, scenario_graph):
            paths.append(path)

    expected = fixture["expected"]
    root_match = set(expected["root_keys"]) == roots
    expected_chains = {tuple(chain) for chain in expected["propagation_chains"]}
    actual_chains = {tuple(path) for path in paths}
    chain_match = expected_chains == actual_chains

    condition_results = {
        name: result
        for relation in potential_relations
        for name, result in relation_condition_results(relation, condition_context).items()
    }
    relevant_condition_names = {
        name
        for relation in potential_relations
        for name in relation.get("conditions", {})
    }
    failed_conditions = sorted({
        name for name, result in condition_results.items()
        if result == "failed" and name in relevant_condition_names
    })
    unknown_conditions = sorted({
        name for name, result in condition_results.items()
        if result == "unknown" and name in relevant_condition_names
    })
    # Shared scenario membership can expose an edge outside this fixture's
    # intended path. Only require explicit truth when its endpoint pair is
    # observed, or when the fixture asserts the condition as true.
    condition_pass = not failed_conditions and not unknown_conditions

    fixture_pass = condition_pass and root_match and chain_match

    failure_reasons = []
    if failed_conditions:
        failure_reasons.extend(f"condition_failed:{name}" for name in failed_conditions)
    if unknown_conditions:
        failure_reasons.extend(f"condition_unknown:{name}" for name in unknown_conditions)
    if not root_match:
        failure_reasons.append("root_mismatch")
    if not chain_match:
        failure_reasons.append("chain_mismatch")

    return {
        "incident_id": fixture["incident_id"],
        "scenario_id": fixture["scenario_id"],
        "observed_type_count": len(observed_types),
        "matched_relation_count": len(matched_relations),
        "traversed_relation_count": len(traversed_relations),
        "annotation_relation_count": len(annotation_relations),
        "root_candidates": "|".join(sorted(roots)),
        "condition_pass": str(int(condition_pass)).lower(),
        "failed_conditions": "|".join(failed_conditions),
        "unknown_conditions": "|".join(unknown_conditions),
        "expected_root_match": str(int(root_match)).lower(),
        "propagation_chain_count": len(paths),
        "chain_match": str(int(chain_match)).lower(),
        "fixture_pass": str(int(fixture_pass)).lower(),
        "failure_reason": "|".join(failure_reasons),
    }


def main():
    types = read_l2_types()
    scenarios = read_json(MODEL_DIR / "scenarios.json")
    relations = read_json(MODEL_DIR / "l2_relations.json")
    scenario_relations = read_json(MODEL_DIR / "scenario_relations.json")
    fixtures = [read_json(path) for path in sorted(FIXTURE_DIR.glob("*.json"))]

    errors, graph, _ = validate(types, read_type_gaps(), read_conditions(), scenarios, relations, scenario_relations)
    if errors:
        for error in errors:
            print(error)
        raise SystemExit(1)

    report_rows = []
    for fixture in fixtures:
        if fixture["scenario_id"] not in {scenario["scenario_id"] for scenario in scenarios["scenarios"]}:
            raise SystemExit(f"fixture 引用不存在的 scenario: {fixture['incident_id']}")
        report_rows.append(replay_fixture(fixture, relations, graph, scenario_relations))

    output_path = REVIEW_DIR / "scenario_replay_report.csv"
    fields = [
        "incident_id", "scenario_id", "observed_type_count", "matched_relation_count", "condition_pass",
        "traversed_relation_count", "annotation_relation_count", "root_candidates",
        "failed_conditions", "unknown_conditions",
        "expected_root_match", "propagation_chain_count", "chain_match",
        "fixture_pass", "failure_reason",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(report_rows)

    negative_fixture_path = FIXTURE_DIR / "negative_condition_unsatisfied.json"
    negative_fixture = {
        "schema": "baseokb.l2.fixture/v1",
        "incident_id": "negative_condition_unsatisfied_001",
        "scenario_id": "sc_power_chain",
        "model_version": "l2_draft_v0.1",
        "observations": [
            {"record_uid": "negative:power-001", "l2_type": "infra.power.facility_supply_interrupt", "scope": "facility-A", "timestamp": "2026-12-07T10:00:00+08:00"},
            {"record_uid": "negative:power-002", "l2_type": "infra.power.ups_input_interrupt", "scope": "ups-A", "timestamp": "2026-12-07T10:00:01+08:00"}
        ],
        "conditions": {"same_power_path": False},
        "expected": {"root_keys": ["infra.power.facility_supply_interrupt", "infra.power.ups_input_interrupt"], "propagation_chains": []}
    }
    negative_fixture_path.write_text(json.dumps(negative_fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    negative_pass, failed, unknown = fixture_condition_pass(negative_fixture, relations["relations"], scenario_relations)
    negative_report = replay_fixture(negative_fixture, relations, graph, scenario_relations)
    if negative_pass or failed != ["same_power_path"] or unknown:
        raise SystemExit("负例条件求值未按预期失败")
    if negative_report["condition_pass"] != "0":
        raise SystemExit("负例回放未按预期失败")

    unknown_fixture_path = FIXTURE_DIR / "negative_condition_unknown.json"
    unknown_fixture = {
        "schema": "baseokb.l2.fixture/v1",
        "incident_id": "negative_condition_unknown_001",
        "scenario_id": "sc_power_chain",
        "model_version": "l2_draft_v0.1",
        "observations": [
            {"record_uid": "negative:power-101", "l2_type": "infra.power.facility_supply_interrupt", "scope": "facility-A", "timestamp": "2026-12-07T10:00:00+08:00"},
            {"record_uid": "negative:power-102", "l2_type": "infra.power.ups_input_interrupt", "scope": "ups-A", "timestamp": "2026-12-07T10:00:01+08:00"}
        ],
        "conditions": {},
        "expected": {"root_keys": ["infra.power.facility_supply_interrupt", "infra.power.ups_input_interrupt"], "propagation_chains": []}
    }
    unknown_fixture_path.write_text(json.dumps(unknown_fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    unknown_report = replay_fixture(unknown_fixture, relations, graph, scenario_relations)
    if unknown_report["condition_pass"] != "0":
        raise SystemExit("负例未知条件未按预期失败")
    if unknown_report["unknown_conditions"] != "same_power_path":
        raise SystemExit("负例未知条件未按预期报告 unknown")
    if unknown_report["failure_reason"] != "condition_unknown:same_power_path":
        raise SystemExit("负例未知条件失败原因不明确")

    print(f"validated scenarios {len(scenarios['scenarios'])}, shared relations {len(relations['relations'])}, scenario relations {len(scenario_relations['relations'])}, fixtures {len(fixtures)}")
    print(f"scenario replay report -> {output_path}")


if __name__ == "__main__":
    main()
