#!/usr/bin/env python3
"""Export a human-readable overview and rule-level lineage for the L2 baseline."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]
MODEL_DIR = MODULE / "model"
REVIEW_DIR = MODULE / "generated/review"

DOMAIN_GROUPS = {
    "compute": ("计算部件", "CPU、内存、主板、总线、网卡、加速器与显存等服务器部件"),
    "storage": ("存储", "物理盘、槽位、扩展柜、RAID 控制器/电池与存储 I/O 路径"),
    "power": ("供电", "市电、柴发、UPS、PDU、PSU、设备掉电与供电冗余"),
    "cooling": ("制冷与环境", "冷机、机房环境、风扇、液冷泵、过滤器、漏液与过热风险"),
    "link": ("链路与光模块", "端口拥塞、链路质量、链路中断/震荡与光模块"),
    "channel": ("通道与可达性", "通道质量、通道不可达、节点不可达与承载路径影响"),
    "control_service": ("网络控制与服务", "BFD、路由协议、二层控制、转发表、防火墙、VPN/NAT、IP 冲突、WDM、组播与时钟"),
    "observation": ("管理面与观测", "管理通道故障与观测缺失/热效应标注"),
}


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def domain_group(l2_type):
    if l2_type.startswith("infra.compute."):
        return "compute"
    if l2_type.startswith("infra.storage."):
        return "storage"
    if l2_type.startswith("infra.power."):
        return "power"
    if l2_type.startswith(("infra.cooling.", "infra.liquid.", "infra.thermal.")):
        return "cooling"
    if l2_type.startswith("infra.management.") or l2_type.startswith("infra.observation."):
        return "observation"
    if l2_type in {
        "infra.network.channel_quality_degrade",
        "infra.network.channel_reachability_failure",
        "infra.network.node_reachability_failure",
    }:
        return "channel"
    if l2_type.startswith("infra.network."):
        return "link" if any(
            token in l2_type for token in ("link", "optical", "port_congestion")
        ) else "control_service"
    return "other"


def relation_text(relation):
    condition_ids = "|".join(relation.get("conditions", {}))
    return (
        f"`{relation['relation']}` → `{relation['to']}`"
        f"（`{relation['id']}`，条件：{condition_ids or '无'}）"
    )


def main():
    types = {row["l2_type"]: row for row in read_csv(REVIEW_DIR / "l2_type_draft.csv")}
    mapping_rows = read_csv(REVIEW_DIR / "l2_candidate_mapping_draft.csv")
    coverage = {row["l2_type"]: row for row in read_csv(REVIEW_DIR / "l2_type_relation_coverage.csv")}
    relations = read_json(MODEL_DIR / "l2_relations.json")["relations"]
    scenario_relations = read_json(MODEL_DIR / "scenario_relations.json")["relations"]
    scenarios = {row["scenario_id"]: row for row in read_json(MODEL_DIR / "scenarios.json")["scenarios"]}
    gaps = read_json(MODEL_DIR / "l2_type_gaps.json")["gaps"]

    scenario_ids_by_relation = defaultdict(set)
    for ref in scenario_relations:
        scenario_ids_by_relation[ref["relation_id"]].add(ref["scenario_id"])
    scenario_ids_by_type = defaultdict(set)
    for scenario in scenarios.values():
        for l2_type in scenario["involved_types"]:
            scenario_ids_by_type[l2_type].add(scenario["scenario_id"])

    relations_by_from = defaultdict(list)
    for relation in relations:
        relations_by_from[relation["from"]].append(relation)
    mapping_by_l2 = defaultdict(list)
    for row in mapping_rows:
        if row["l2_decision"] == "map_to_l2":
            mapping_by_l2[row["l2_type"]].append(row)

    # Rule-level lineage from the three rule draft files.
    rules_by_candidate = defaultdict(list)
    for domain in ("server", "network", "dci"):
        path = REVIEW_DIR / f"{domain}_rule_type_draft.csv"
        for row in read_csv(path):
            row["domain"] = domain
            rules_by_candidate[row["candidate_fault_type"]].append(row)

    lineage_fields = [
        "record_uid", "source_rule_id", "rule_name", "domain", "channel",
        "enabled", "candidate_fault_type", "family_type", "l2_type", "l2_name",
        "semantic_role", "scenario_ids", "relation_ids", "relation_conditions",
        "evidence_basis",
        "incident_support_count", "raw_ref",
    ]
    lineage_path = REVIEW_DIR / "l2_alert_lineage.csv"
    with lineage_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=lineage_fields)
        writer.writeheader()
        for l2_type in sorted(types):
            relation_ids = sorted(
                relation["id"] for relation in relations_by_from[l2_type]
            )
            relations_by_id = {
                relation["id"]: relation for relation in relations_by_from[l2_type]
            }
            relation_conditions = "|".join(
                f"{relation_id}:{','.join(relations_by_id[relation_id].get('conditions', {})) or 'none'}"
                for relation_id in relation_ids
            )
            scenario_ids = "|".join(sorted(scenario_ids_by_type[l2_type]))
            for mapping in mapping_by_l2[l2_type]:
                candidate = mapping["candidate_fault_type"]
                for rule in rules_by_candidate[candidate]:
                    writer.writerow({
                        "record_uid": rule["record_uid"],
                        "source_rule_id": rule["source_rule_id"],
                        "rule_name": rule["rule_name"],
                        "domain": rule["domain"],
                        "channel": rule["channel"],
                        "enabled": rule["enabled"],
                        "candidate_fault_type": candidate,
                        "family_type": mapping["family_type"],
                        "l2_type": l2_type,
                        "l2_name": types[l2_type]["l2_name"],
                        "semantic_role": coverage[l2_type]["semantic_role"],
                        "scenario_ids": scenario_ids,
                        "relation_ids": "|".join(relation_ids),
                        "relation_conditions": relation_conditions,
                        "evidence_basis": types[l2_type]["evidence_basis"],
                        "incident_support_count": types[l2_type]["incident_support_count"],
                        "raw_ref": rule["raw_ref"],
                    })

    grouped_types = defaultdict(list)
    for l2_type in sorted(types):
        grouped_types[domain_group(l2_type)].append(l2_type)

    decision_counts = Counter(row["l2_decision"] for row in mapping_rows)
    relation_counts = Counter(relation["relation"] for relation in relations)
    output = []
    output.append("# BaseOKB L2 人读总览")
    output.append("")
    output.append("> 状态：这是 `l2_draft_v0.1` 结构基线。类型与关系来自告警规则和专家假设，"
                  "所有 `incident_support_count=0`，尚未经真实事故验证。")
    output.append("")
    output.append("## 总规模")
    output.append("")
    output.append("- 84 个 L2 draft 类型，其中 83 个来自告警规则，1 个为推断型 `liquid_loop_degrade`。")
    output.append(f"- 166 个 candidate 类型：{decision_counts['map_to_l2']} 个映射 L2，"
                  f"{decision_counts['hold_active']} 个 hold_active，{decision_counts['hold']} 个 hold，"
                  f"{decision_counts['state_event_only']} 个状态事件。")
    output.append("- 885 条生产规则进入当前统计。")
    output.append(f"- {len(scenarios)} 个场景；场景是类型图的切片，权威关系在 `model/l2_relations.json`。")
    output.append(f"- 69 条共享关系：{relation_counts['trigger']} 条 trigger 用于根因传播，"
                  f"{relation_counts['risk']} 条 risk、{relation_counts['indicate']} 条 indicate 仅作标注。")
    output.append("- 80 个条件，均登记证据要求，默认 `unevaluated`。")
    output.append("- 4 个显式类型缺口，未混入 84 个 L2 类型。")
    output.append("- 25 个 fixture：23 个结构正例通过，2 个条件负例按预期失败；这不代表真实事故验证。")
    output.append("")
    output.append("语义角色 `root / intermediate / terminal / risk_only / isolated_by_design` "
                  "仅表示当前关系覆盖和审核位置，不代表已确认根因、物理层级或故障严重度。")
    output.append("")
    output.append("## 八个对象域")
    output.append("")
    for group_id, (name, description) in DOMAIN_GROUPS.items():
        l2_types = grouped_types[group_id]
        candidate_count = sum(int(types[t]["candidate_count"]) for t in l2_types)
        rule_count = sum(int(types[t]["rule_count"]) for t in l2_types)
        trigger_count = sum(
            1 for relation in relations
            if relation["from"] in l2_types and relation["relation"] == "trigger"
        )
        output.append(f"### {name}")
        output.append("")
        output.append(f"包含 {len(l2_types)} 个 L2 类型、{candidate_count} 个 candidate、{rule_count} 条规则、"
                      f"{trigger_count} 条 trigger 出边。{description}。")
        output.append("")
        output.append("| L2 类型 | 告警 candidate | 规则 | 语义角色 | 场景 | 出边 |")
        output.append("|---|---|---:|---|---|---|")
        for l2_type in l2_types:
            type_row = types[l2_type]
            candidates = "<br>".join(mapping["candidate_fault_type"] for mapping in mapping_by_l2[l2_type]) or "推断型"
            scenario_ids = "<br>".join(sorted(scenario_ids_by_type[l2_type])) or "-"
            outgoing = "<br>".join(relation_text(relation) for relation in relations_by_from[l2_type]) or "-"
            output.append(
                f"| `{l2_type}`<br>{type_row['l2_name']} | {candidates} | {type_row['rule_count']} | "
                f"{coverage[l2_type]['semantic_role']} | {scenario_ids} | {outgoing} |"
            )
        output.append("")

    output.append("## 横切视图：风险、容量与预测性健康")
    output.append("")
    output.append("该视图不是新的本体域，类型仍归属上述对象域。这里按语义角色或状态展示风险类类型，"
                  "汇总时不重复计入对象域数量。")
    output.append("")
    risk_types = [t for t in sorted(types) if "pressure" in t or "degrade" in t or "health" in t or "predict" in t]
    output.append("| L2 类型 | 对象域 | 语义角色 | 说明 |")
    output.append("|---|---|---|---|")
    for l2_type in risk_types:
        group_id = domain_group(l2_type)
        group_name = DOMAIN_GROUPS.get(group_id, ("其他", ""))[0]
        output.append(
            f"| `{l2_type}` | {group_name} | {coverage[l2_type]['semantic_role']} | {types[l2_type]['l2_name']} |"
        )
    output.append("")

    output.append("## 场景索引")
    output.append("")
    output.append("| 场景 | 名称 | 涉及类型数 | 关系数 | Trigger 主链 | 语义 |")
    output.append("|---|---|---:|---:|---|---|")
    for scenario_id in sorted(scenarios):
        scenario = scenarios[scenario_id]
        relation_count = sum(1 for ref in scenario_relations if ref["scenario_id"] == scenario_id)
        scenario_relation_ids = {
            ref["relation_id"] for ref in scenario_relations
            if ref["scenario_id"] == scenario_id
        }
        trigger_relations = [
            relation for relation in relations
            if relation["id"] in scenario_relation_ids and relation["relation"] == "trigger"
        ]
        graph = defaultdict(list)
        for relation in trigger_relations:
            graph[relation["from"]].append(relation["to"])

        def walk_chain(node):
            targets = graph.get(node, [])
            if not targets:
                return [node]
            return [node] + walk_chain(targets[0])

        chain_starts = set(graph) - {target for targets in graph.values() for target in targets}
        main_chains = "<br>".join(
            " → ".join(f"`{node}`" for node in walk_chain(start))
            for start in sorted(chain_starts)
        ) or "-"
        output.append(
            f"| `{scenario_id}` | {scenario['name']} | {len(scenario['involved_types'])} | "
            f"{relation_count} | {main_chains} | {scenario['description']} |"
        )
    output.append("")

    output.append("## 共享关系")
    output.append("")
    output.append("| 关系 | 类型 | 语义 | 条件 | 场景 | 证据状态 |")
    output.append("|---|---|---|---|---|---|")
    for relation in relations:
        condition_ids = "|".join(relation.get("conditions", {})) or "-"
        scenario_ids = "<br>".join(sorted(scenario_ids_by_relation[relation["id"]])) or "-"
        output.append(
            f"| `{relation['id']}` | `{relation['from']}` → `{relation['to']}` | "
            f"`{relation['relation']}` | {condition_ids} | {scenario_ids} | "
            f"`{relation['evidence_basis']}`, support={relation['incident_support_count']} |"
        )
    output.append("")

    output.append("## Hold 与类型缺口")
    output.append("")
    output.append("这些项不是已确认故障类型，也不是已排除项；它们表示证据不足、状态待判或需要新增本体。")
    output.append("")
    output.append("| 类别 | 类型/缺口 | 原因 |")
    output.append("|---|---|---|")
    for row in mapping_rows:
        if row["l2_decision"] != "map_to_l2":
            output.append(
                f"| {row['l2_decision']} | `{row['candidate_fault_type']}` | {row['hold_reason']} |"
            )
    for gap in gaps:
        output.append(f"| gap | `{gap['gap_type']}` | {gap['reason']} |")
    output.append("")

    output.append("## 规则级溯源")
    output.append("")
    output.append("完整规则级视图见 [l2_alert_lineage.csv](../generated/review/l2_alert_lineage.csv)。当前结论摘要见 [conclusions](../../conclusions/README.md)。")
    output.append("链路为 `record_uid/source_rule_id → candidate_fault_type → L2 type → scenario → relation → condition`；"
                  "`relation_conditions` 按 `relation_id:condition_id,condition_id` 保留边与条件的对应关系。")
    output.append("")

    output_path = MODULE / "docs/development/l2-human-overview.md"
    output_path.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"L2 human overview -> {output_path}")
    print(f"L2 alert lineage {sum(1 for _ in lineage_path.open()) - 1} rows -> {lineage_path}")


if __name__ == "__main__":
    main()
