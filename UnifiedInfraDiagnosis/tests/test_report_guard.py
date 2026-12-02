"""飞轮回写守卫（生产语义，stub 客户端——不碰真库）。

复核发现的偏差①：report 节点此前无条件回写 confirmed——测试反复跑把
宕机边喂成 curated（飞轮吃测试数据）。守卫语义：
- pending_checks 未清零（判定未验证）→ 不回写
- report_enabled=False（测试/演示）→ 不回写
- 无待验证项 + 回写开启 → 回写 confirmed
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from diagnosis import api
from diagnosis.graphs.judge_graph import build_graph, init_state
from diagnosis.tools.okb import OkbClient


class StubOkb(OkbClient):
    """记录 report 调用的 stub：其余原语返回固定结构。"""

    def __init__(self, pending: bool, blank: bool = False):
        self.reported_edges: list[str] = []
        self.gaps: list[tuple[str, str]] = []
        self._pending = pending
        self._blank = blank
        self.reads = []

    def healthz(self) -> bool:
        return True

    def lookup(self, signature: str, include_draft: bool = True) -> dict:
        self.reads.append(("lookup", include_draft))
        if signature == "DRAFT-ONLY" and not include_draft:
            return {"candidates": []}
        return {"candidates": [{"stable_code": "x.fault", "name": "x"}]}

    def trace(self, code: str, max_hops: int = 6, top_k: int = 10,
              include_draft: bool = True, facts: dict | None = None) -> dict:
        self.reads.append(("trace", include_draft))
        if self._blank:
            # 知识空白：归一命中但无因果出边、无关联关系
            return {"chains": [], "relations": []}
        hops = [{"target_stable_code": "x.down", "edge_id": "edge-1", "revision_id": "r1",
                 "evidence_level": "curated"}]
        evaluations = [{"fact_key": "cond", "op": "eq", "result": "unknown" if self._pending else "true"}]
        if self._pending:
            hops[0]["evaluations"] = evaluations
        peer = "x.proposed" if include_draft else "x.signed"
        return {"chains": [{"hops": hops}], "relations": [
            {"edge_kind": "same_event", "edge_id": "peer-1", "other_stable_code": peer},
        ]}

    def indications(self, anomaly_code: str, direction: str = "incoming",
                    facts: dict | None = None, include_draft: bool = False) -> dict:
        self.reads.append(("indications", include_draft))
        cause = "x.proposed_cause" if include_draft else "x.signed_cause"
        result = "unknown" if self._pending else "passed"
        return {"indications": [{
            "other_code": cause, "other_name": cause, "edge_id": "ind-1", "revision_id": "r1",
            "conditions": [{"fact_key": "premise", "op": "eq", "value": "yes", "label": "前提"}],
            "evaluations": [{"fact_key": "premise", "op": "eq", "result": result}],
        }]}

    def report(self, diagnosis_ref: str, edge_id: str, verdict: str, notes: str = "") -> dict:
        self.reported_edges.append(edge_id)
        return {"ok": True}

    def report_gap(self, anomaly_code: str, diagnosis_ref: str, notes: str = "") -> dict:
        self.gaps.append((anomaly_code, diagnosis_ref))
        return {"recorded": True, "gap_id": "gap-1"}


def _run(stub: StubOkb, report_enabled: bool) -> dict:
    graph = build_graph(stub)
    return graph.invoke(init_state("TEST-SIG", report_enabled=report_enabled))


def test_report_blocked_when_unverified():
    """待验证条件未清零：不回写（判定未确证不产出置信）。"""
    stub = StubOkb(pending=True)
    state = _run(stub, report_enabled=True)
    assert state["pending_checks"], "前置：应有待验证项"
    assert state["reported"] is False
    assert stub.reported_edges == []


def test_report_blocked_in_test_mode():
    """测试/演示模式（report_enabled=False）：即使判定已确证也不回写。"""
    stub = StubOkb(pending=False)
    state = _run(stub, report_enabled=False)
    assert state["reported"] is False
    assert stub.reported_edges == []


def test_report_writes_when_verified_and_enabled():
    """已确证 + 回写开启：回写主链每跳（生产路径语义）。"""
    stub = StubOkb(pending=False)
    state = _run(stub, report_enabled=True)
    assert state["reported"] is True
    assert stub.reported_edges == ["edge-1"]
    assert stub.reads == [("lookup", False), ("trace", False), ("indications", False)]
    assert state["conclusion"]["cross_domain_peers"][0]["other_code"] == "x.signed"


def test_gap_reported_when_blank_and_enabled():
    """知识空白 + 回写开启：登记空白进添加环（anomaly_code + diagnosis_ref）。"""
    stub = StubOkb(pending=False, blank=True)
    state = _run(stub, report_enabled=True)
    assert state["gap_reported"] is True
    assert stub.gaps == [("x.fault", "diagnosis:TEST-SIG")]
    # 空白场景无链可回写：飞轮与空白上报互斥
    assert state["reported"] is False and stub.reported_edges == []


def test_gap_blocked_in_test_mode():
    """测试/演示模式（report_enabled=False）：空白不上报，不污染治理队列。"""
    stub = StubOkb(pending=False, blank=True)
    state = _run(stub, report_enabled=False)
    assert state["gap_reported"] is False
    assert stub.gaps == []


def test_gap_not_reported_when_knowledge_exists():
    """图上已有可用知识（有链/有关联）：不误报空白。"""
    stub = StubOkb(pending=False)
    state = _run(stub, report_enabled=True)
    assert state["gap_reported"] is False
    assert stub.gaps == []


def test_console_preview_is_explicit_and_isolated(monkeypatch):
    stub = StubOkb(pending=False)
    monkeypatch.setattr(api, "OkbClient", lambda: stub)
    monkeypatch.setattr(api, "_LAST_DIAGNOSIS", {})
    client = TestClient(api.app)

    def run(**options):
        resp = client.post("/api/diagnosis/run", json={"alert_signature": "DRAFT-ONLY", **options})
        resp.raise_for_status()
        return json.loads(resp.text.split("event: done\ndata: ")[1])

    formal = run()
    assert formal["conclusion"]["status"] == "unmapped_alert"
    assert stub.reads == [("lookup", False)]  # 未命中不重试草稿
    preview = run(include_draft=True)
    assert preview["conclusion"]["preview"] is True
    assert preview["conclusion"]["cross_domain_peers"][0]["other_code"] == "x.proposed"
    assert preview["conclusion"]["candidate_causes"][0]["cause_code"] == "x.proposed_cause"
    assert stub.reads[1:] == [("lookup", True), ("trace", True), ("indications", True)]
    assert api._LAST_DIAGNOSIS["conclusion"] == formal["conclusion"]
    assert not preview["reported"] and not stub.reported_edges

    # 即使调用方误开回写，草稿预览仍不能进入飞轮。
    graph = build_graph(stub)
    result = graph.invoke({**init_state("TEST-SIG"), "include_draft": True})
    assert not result["reported"] and not stub.reported_edges


def test_storm_and_explore_use_formal_knowledge(monkeypatch):
    from diagnosis.graphs.explore import _build_tools
    from diagnosis.graphs.storm_graph import verify_against_okb
    from diagnosis.tools.inventory import FixtureInventory

    stub = StubOkb(pending=False)
    verify = verify_against_okb(stub)
    assert verify({"grouped": {"code": "x.alert"}, "root_cause": {"stable_code": "x.proposed"}})["verify"] == "topology_inferred"
    assert stub.reads == [("trace", False), ("trace", False), ("indications", False)]

    tools = _build_tools(stub, FixtureInventory())
    tools["lookup_alert"]("TEST-SIG")
    tools["trace_causal"]("x.fault", facts={"cond": True})
    assert stub.reads[-2:] == [("lookup", False), ("trace", False)]
    assert "error" in tools["get_evidence"]("unseen-edge")
    monkeypatch.setattr(stub, "evidence", lambda ref: {"revision_id": "new-draft"})
    assert "error" in tools["get_evidence"]("edge-1")
    monkeypatch.setattr(stub, "evidence", lambda ref: {"revision_id": "r1"})
    assert tools["get_evidence"]("edge-1") == {"revision_id": "r1"}
