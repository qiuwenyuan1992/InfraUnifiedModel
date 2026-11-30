"""知识场景 AI 解释（SSE 流式）：解释这个场景、还缺什么、可能的问题。

用户定位（2026-11-23）：知识总览的场景卡片加大模型辅助——点"AI 解释"，
LLM 基于场景详情（scenario+nodes+edges）作答。纪律与诊断对话一致：
上下文由调用方注入、LLM 不自由遍历图；未配置 422 降级；只读不回写 OKB。
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from diagnosis.api import app
from diagnosis.tools.okb import OkbClient

SCENARIO_PAYLOAD = {
    "scenario": {
        "code": "rack-power-lost", "name": "机柜掉电",
        "domain": "power", "description": "机柜供电丢失的传播场景",
    },
    "nodes": [
        {"stable_code": "power.rack.busbar.input_lost", "name": "母线失电",
         "status": "curated", "severity_online": "P1"},
        {"stable_code": "net.port.down", "name": "端口宕",
         "status": "draft", "severity_online": "P2"},
    ],
    "edges": [
        {"source_code": "power.rack.busbar.input_lost", "target_code": "net.port.down",
         "evidence_level": "inferred", "confidence": 0.4, "status": "draft",
         "edge_kind": "causal"},
    ],
}


@pytest.fixture(scope="module")
def client():
    if not OkbClient().healthz():
        pytest.skip("OKB server 未运行（18090），解释端点测试跳过")
    return TestClient(app)


def _parse_sse(lines) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for l in lines:
        if l.startswith("event: "):
            events.append((l[7:], {}))
        elif l.startswith("data: ") and events:
            events[-1] = (events[-1][0], json.loads(l[6:]))
    return events


def test_explain_unconfigured_422(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """未配置 LLM：422 降级（只读辅助同样守纪律）。"""
    for k in ("OKB_LLM_BASE_URL", "OKB_LLM_API_KEY", "OKB_LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    resp = client.post("/api/diagnosis/okb/explain/stream", json=SCENARIO_PAYLOAD)
    assert resp.status_code == 422
    assert "未配置" in resp.json()["detail"]


def test_explain_streams_with_injected_context(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """配置假 LLM：流式事件序 reasoning/answer → done；上下文必须注入（场景数据进 prompt）。"""
    monkeypatch.setenv("OKB_LLM_BASE_URL", "https://gw.example/v1")
    monkeypatch.setenv("OKB_LLM_API_KEY", "k")

    captured: dict = {}

    def fake_stream(self, system, user, history=None):
        captured["system"], captured["user"] = system, user
        yield {"kind": "reasoning", "delta": "思考…"}
        yield {"kind": "answer", "delta": "解释…"}
        yield {"kind": "answer", "delta": "完毕"}

    from diagnosis.tools import llm as llm_mod
    monkeypatch.setattr(llm_mod.LlmClient, "chat_stream", fake_stream)

    with client.stream("POST", "/api/diagnosis/okb/explain/stream",
                       json=SCENARIO_PAYLOAD) as resp:
        assert resp.status_code == 200
        events = _parse_sse(resp.iter_lines())

    kinds = [ev for ev, _ in events]
    assert kinds[0] == "reasoning_delta"
    assert "answer_delta" in kinds
    assert kinds[-1] == "done", "必须以 done 收尾"

    # 上下文注入验证：场景数据必须进 prompt（LLM 不自由遍历图）
    assert "rack-power-lost" in captured["user"]
    assert "power.rack.busbar.input_lost" in captured["user"]
    assert "net.port.down" in captured["user"]
    # 提示词要求三段结构（解释/缺什么/可能的问题）
    assert "缺" in captured["system"]


def test_explain_prompt_contains_edge_semantics(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """前置知识：提示词必须告知边语义（same_event=同事件两侧观测，方向无因果含义）。

    用户实测（2026-11-23）：LLM 缺前置知识时会把 same_event 边当因果边
    质疑方向存疑（server.nic.link_down → net.port.down "方向可能反了"）——
    实际 same_event 本就是同一事件的两侧观测，方向设计如此。
    """
    monkeypatch.setenv("OKB_LLM_BASE_URL", "https://gw.example/v1")
    monkeypatch.setenv("OKB_LLM_API_KEY", "k")

    captured: dict = {}

    def fake_stream(self, system, user, history=None):
        captured["system"] = system
        yield {"kind": "answer", "delta": "ok"}

    from diagnosis.tools import llm as llm_mod
    monkeypatch.setattr(llm_mod.LlmClient, "chat_stream", fake_stream)

    with client.stream("POST", "/api/diagnosis/okb/explain/stream",
                       json=SCENARIO_PAYLOAD) as resp:
        assert resp.status_code == 200

    sys_prompt = captured["system"]
    # 边语义三分前置知识：same_event 方向无因果含义，禁止质疑其方向
    assert "same_event" in sys_prompt
    assert "两侧观测" in sys_prompt
    assert "same_family" in sys_prompt
    # 证据等级语义（inferred 不可与 curated 混谈）
    assert "inferred" in sys_prompt


def test_explain_rejects_empty_scenario(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """空场景：422（无可解释数据）。"""
    monkeypatch.setenv("OKB_LLM_BASE_URL", "https://gw.example/v1")
    monkeypatch.setenv("OKB_LLM_API_KEY", "k")
    resp = client.post("/api/diagnosis/okb/explain/stream",
                       json={"scenario": {}, "nodes": [], "edges": []})
    assert resp.status_code == 422
