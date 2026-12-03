"""BaseOKB L2 故障知识图谱：把 docs/kg 的只读知识资产转换为可验证的图数据。

纪律：
- 只做形态转换，不新增知识；
- 每条边必须有出处（source_ref）；
- 通配/未入库/保留位端点不静默丢弃，进 pending；
- same_event / same_family 保留但不可因果遍历。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
KG_DIR = REPO_DIR / "UnifiedInfraOKB" / "docs" / "kg"
L2_DIR = BASE_DIR / "knowledge" / "l2"

DICT_FILES = [
    ("故障字典-动环.md", "dci"),
    ("故障字典-网络.md", "network"),
    ("故障字典-服务器.md", "server"),
]
EDGE_FILE = "因果边清单-draft.md"

DOMAIN_BY_PREFIX = {
    "net": "network",
    "server": "server",
    "storage": "server",
    "gpu": "server",
    "power": "dci",
    "cooling": "dci",
    "env": "dci",
}

EVIDENCE_MAP = {
    "runtime": "runtime_verified",
    "infer": "inferred",
    "ind": "doc_explicit",
}
EVIDENCE_ALLOWED = set(EVIDENCE_MAP.values())
KINDS_ALLOWED = {"causal", "same_event", "same_family"}

CODE_RE = re.compile(r"`([^`]+)`")
CODE_FULL_RE = re.compile(r"`([^`]+)`\s*$")
CODE_VALID_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
STAR_RE = re.compile(r"[*]")


def _rel(path: Path) -> str:
    return path.relative_to(REPO_DIR).as_posix()


def _split_row(line: str):
    s = line.strip()
    if not s.startswith("|"):
        return None
    s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _plain(text: str) -> str:
    return text.replace("**", "").strip()


def _optional(text: str) -> str:
    text = _plain(text)
    return "" if text in {"", "—", "-", "–"} else text


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _edge_id(kind: str, sources, target: str, conditions: str, time_scale: str) -> str:
    payload = {
        "kind": kind,
        "sources": sorted(sources),
        "target": target,
        "conditions": conditions,
        "time_scale": time_scale,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:16]


def _evidence(raw: str) -> str:
    text = _plain(raw)
    prefix = text.split("（")[0].split("(")[0].strip().lower()
    if prefix not in EVIDENCE_MAP:
        raise ValueError(f"无法识别的证据等级: {raw!r}")
    return EVIDENCE_MAP[prefix]


def parse_dicts(kg_dir: Path = KG_DIR):
    """返回 (nodes, skipped)。skipped 记录看起来像码但列数不符的行，供审计。"""
    nodes: dict[str, dict] = {}
    skipped = []
    for filename, declared_domain in DICT_FILES:
        path = kg_dir / filename
        lines = path.read_text(encoding="utf-8").splitlines()
        for line_no, line in enumerate(lines, 1):
            cells = _split_row(line)
            if not cells:
                continue
            m = CODE_FULL_RE.fullmatch(cells[0].strip())
            if not m:
                continue
            code = m.group(1).strip()
            if len(cells) != 5:
                skipped.append(
                    {
                        "source_ref": f"{_rel(path)}#L{line_no}",
                        "reason": "unexpected_column_count",
                        "text": line.strip(),
                    }
                )
                continue
            if STAR_RE.search(code) or not CODE_VALID_RE.fullmatch(code):
                continue
            prefix = code.split(".", 1)[0]
            domain = DOMAIN_BY_PREFIX.get(prefix, declared_domain)
            node = {
                "stable_code": code,
                "name": _plain(cells[1]),
                "domain": domain,
                "observation": _optional(cells[2]),
                "level": _optional(cells[3]),
                "status": _optional(cells[4]),
                "source_ref": f"{_rel(path)}#L{line_no}",
            }
            if code in nodes:
                if nodes[code] != node:
                    raise ValueError(
                        f"字典码重复且内容冲突: {code} "
                        f"({nodes[code]['source_ref']} vs {node['source_ref']})"
                    )
                continue
            nodes[code] = node
    return nodes, skipped


def parse_edges(kg_dir: Path = KG_DIR):
    """返回 (edges, pending, skipped)。

    只解析 same_event / same_family / causal 三类表格。
    indicate 表按 docs/kg 纪律不进传播链，单独计数不建边。
    """
    path = kg_dir / EDGE_FILE
    lines = path.read_text(encoding="utf-8").splitlines()
    edges = []
    pending = []
    skipped = []
    kind = None

    for line_no, line in enumerate(lines, 1):
        if line.startswith("## "):
            if "same_event" in line:
                kind = "same_event"
            elif "same_family" in line:
                kind = "same_family"
            elif "causal" in line:
                kind = "causal"
            else:
                kind = None
            continue
        if line.startswith("### "):
            if "indicate" in line:
                kind = "indicate"
            continue
        if kind not in {"same_event", "same_family", "causal"}:
            continue

        cells = _split_row(line)
        if not cells:
            continue
        first = cells[0]
        if "→" not in first and "↔" not in first:
            continue

        source_ref = f"{_rel(path)}#L{line_no}"
        codes = [c.strip() for c in CODE_RE.findall(first)]
        if not codes:
            skipped.append({"source_ref": source_ref, "reason": "no_code", "text": line.strip()})
            continue

        if "↔" in first:
            if len(codes) < 2:
                skipped.append({"source_ref": source_ref, "reason": "unpaired", "text": line.strip()})
                continue
            pairs = [(codes[0], target) for target in codes[1:]]
            conditions = _plain(cells[1]) if len(cells) > 1 else ""
            evidence_raw = cells[2] if len(cells) > 2 else ""
            derivation = _plain(cells[3]) if len(cells) > 3 else ""
            time_scale = ""
        else:
            if first.count("→") != 1:
                skipped.append({"source_ref": source_ref, "reason": "ambiguous_arrow", "text": line.strip()})
                continue
            left, right = first.split("→", 1)
            source_codes = [c.strip() for c in CODE_RE.findall(left)]
            target_codes = [c.strip() for c in CODE_RE.findall(right)]
            if not source_codes or len(target_codes) != 1:
                skipped.append({"source_ref": source_ref, "reason": "bad_endpoints", "text": line.strip()})
                continue
            pairs = [(src, target_codes[0]) for src in source_codes]
            conditions = _optional(cells[1]) if len(cells) > 1 else ""
            time_scale = _optional(cells[2]) if len(cells) > 2 else ""
            evidence_raw = cells[3] if len(cells) > 3 else ""
            derivation = _plain(cells[4]) if len(cells) > 4 else ""
            if not evidence_raw:
                skipped.append({"source_ref": source_ref, "reason": "missing_evidence", "text": line.strip()})
                continue

        # 同一行的多源因果必须保留为一条边（条件是与关系），不能拆散
        if "→" in first:
            groups = [([src for src, _ in pairs], pairs[0][1])]
        else:
            groups = [([src], target) for src, target in pairs]

        for sources, target in groups:
            edge = {
                "edge_id": _edge_id(kind, sources, target, conditions, time_scale),
                "kind": kind,
                "sources": sources,
                "target": target,
                "conditions": conditions,
                "time_scale": time_scale,
                "evidence": _evidence(evidence_raw),
                "derivation": derivation,
                "source_ref": source_ref,
                "traversable": kind == "causal",
            }
            missing = [c for c in sources + [target] if STAR_RE.search(c)]
            if not missing:
                missing = []
            edges.append((edge, missing))

    # 去重 + 端点检查需要节点集，放在 build 里做
    return edges, pending, skipped


def build(kg_dir: Path = KG_DIR):
    nodes, dict_skipped = parse_dicts(kg_dir)
    raw_edges, _, edge_skipped = parse_edges(kg_dir)

    committed = []
    pending = []
    seen = set()
    for edge, _ in raw_edges:
        eid = edge["edge_id"]
        if eid in seen:
            pending.append({**edge, "pending_reason": "duplicate_edge"})
            continue
        seen.add(eid)
        missing = [c for c in edge["sources"] + [edge["target"]] if c not in nodes]
        if missing:
            reason = "wildcard_endpoint" if any(STAR_RE.search(c) for c in missing) else "unknown_endpoint"
            pending.append({**edge, "pending_reason": reason, "missing_codes": missing})
            continue
        committed.append(edge)

    committed.sort(key=lambda e: e["edge_id"])
    pending.sort(key=lambda e: (e["pending_reason"], e["edge_id"]))

    inputs = {}
    for filename, _ in DICT_FILES:
        p = kg_dir / filename
        inputs[_rel(p)] = _sha256(p)
    p = kg_dir / EDGE_FILE
    inputs[_rel(p)] = _sha256(p)

    manifest = {
        "schema": "baseokb-l2/v1",
        "inputs": inputs,
        "counts": {
            "nodes": len(nodes),
            "edges": len(committed),
            "pending": len(pending),
            "causal": sum(1 for e in committed if e["kind"] == "causal"),
            "same_event": sum(1 for e in committed if e["kind"] == "same_event"),
            "same_family": sum(1 for e in committed if e["kind"] == "same_family"),
        },
        "skipped": {
            "dict_rows": dict_skipped,
            "edge_rows": edge_skipped,
        },
    }
    return {
        "nodes": [nodes[k] for k in sorted(nodes)],
        "edges": committed,
        "pending": pending,
        "manifest": manifest,
    }


def validate(result) -> list[str]:
    errors = []
    nodes = {n["stable_code"]: n for n in result["nodes"]}
    if len(nodes) != len(result["nodes"]):
        errors.append("节点 stable_code 重复")
    for n in result["nodes"]:
        if not CODE_VALID_RE.fullmatch(n["stable_code"]) or STAR_RE.search(n["stable_code"]):
            errors.append(f"非法节点码: {n['stable_code']}")
        if n["domain"] not in {"network", "server", "dci"}:
            errors.append(f"非法域: {n['stable_code']} -> {n['domain']}")
        if not n.get("source_ref"):
            errors.append(f"节点缺少 source_ref: {n['stable_code']}")

    ids = set()
    for e in result["edges"]:
        tag = e["edge_id"]
        if tag in ids:
            errors.append(f"边重复: {tag}")
        ids.add(tag)
        if e["kind"] not in KINDS_ALLOWED:
            errors.append(f"非法边类型: {tag} {e['kind']}")
        if e["traversable"] != (e["kind"] == "causal"):
            errors.append(f"traversable 与边类型不一致: {tag}")
        if e["evidence"] not in EVIDENCE_ALLOWED:
            errors.append(f"非法证据等级: {tag} {e['evidence']}")
        if not e.get("source_ref"):
            errors.append(f"边缺少 source_ref: {tag}")
        if not e["sources"] or not e["target"]:
            errors.append(f"边端点为空: {tag}")
        if e["target"] in e["sources"]:
            errors.append(f"自环: {tag}")
        for c in e["sources"] + [e["target"]]:
            if c not in nodes:
                errors.append(f"端点不在图中: {tag} -> {c}")
            if STAR_RE.search(c):
                errors.append(f"通配端点进入主图: {tag} -> {c}")
    return errors


def serialize(result) -> dict[str, str]:
    def dump(rows):
        return "".join(
            json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows
        )

    return {
        "nodes.jsonl": dump(result["nodes"]),
        "edges.jsonl": dump(result["edges"]),
        "pending.jsonl": dump(result["pending"]),
        "manifest.json": json.dumps(result["manifest"], ensure_ascii=False, sort_keys=True, indent=2) + "\n",
    }


def write(result, out_dir: Path = L2_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in serialize(result).items():
        path = out_dir / name
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written


def load(out_dir: Path = L2_DIR):
    def read(name):
        path = out_dir / name
        if not path.exists():
            raise FileNotFoundError(f"缺少 {path}，先运行 tools/build_l2.py")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    return {
        "nodes": read("nodes.jsonl"),
        "edges": read("edges.jsonl"),
        "pending": read("pending.jsonl"),
        "manifest": json.loads((out_dir / "manifest.json").read_text(encoding="utf-8")),
    }


def trace(result, code: str, direction: str = "down", depth: int = 3):
    """只沿 causal 边遍历；返回路径列表。多源边在反查时逐源分支，正查时标出 requires。"""
    if direction not in {"down", "up"}:
        raise ValueError("direction 只能是 down 或 up")
    nodes = {n["stable_code"]: n for n in result["nodes"]}
    if code not in nodes:
        raise KeyError(f"图中没有节点 {code}")

    index = {c: [] for c in nodes}
    for e in result["edges"]:
        if not e["traversable"]:
            continue
        if direction == "down":
            for src in e["sources"]:
                index[src].append(e)
        else:
            index[e["target"]].append(e)

    paths = []

    def walk(current, node_path, edge_path):
        if len(edge_path) >= depth:
            return
        for e in index[current]:
            if direction == "down":
                nxt = e["target"]
                requires = [s for s in e["sources"] if s != current]
            else:
                others = [s for s in e["sources"] if s not in node_path]
                if not others:
                    continue
                nxt = others[0]
                requires = []
            if nxt in node_path:
                continue
            step = {
                "edge_id": e["edge_id"],
                "kind": e["kind"],
                "evidence": e["evidence"],
                "conditions": e["conditions"],
                "time_scale": e["time_scale"],
                "source_ref": e["source_ref"],
                "derivation": e["derivation"],
            }
            if requires:
                step["requires"] = requires
            new_nodes = node_path + [nxt]
            new_edges = edge_path + [step]
            paths.append({"path": new_nodes, "edges": new_edges})
            walk(nxt, new_nodes, new_edges)

    walk(code, [code], [])
    return paths
