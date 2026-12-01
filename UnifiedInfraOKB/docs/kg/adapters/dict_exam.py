#!/usr/bin/env python3
"""闭卷考试（可回归）：字典是考生唯一输入，考题=cloudbee adapter 的 adapter_gap 桶。

定位（2026-11-23 拍板）：非纯回归测试——LLM 读描述（非名字）能区分两类：
  adapter_gap_confirmed  LLM 映射到字典实码 → 码在、机械规则没写（规则表增强靶子）
  dict_gap_candidate    LLM 答 unmapped → 字典可能真缺（人工复核清单）
判卷纪律：LLM 发明的码（非字典表行）计为 violation 单列——那也是发现（提示词约束失效或字典表述误导）。

用法：先 source .env（OKB_LLM_*），再 python3 dict_exam.py
输出：raw/server/exam_adapter_gap.json（Git 事实源）+ 终端摘要
"""
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
KG = os.path.dirname(HERE)
DICT_MD = os.path.join(KG, "故障字典-服务器.md")
OG_MD = os.path.join(KG, "观测族与判别要点-draft.md")
MAP_JSON = os.path.join(KG, "raw/server/alert_mappings.json")
OUT = os.environ.get("OKB_EXAM_OUT", "/tmp/exam_adapter_gap.json")  # 模型输出不进 Git（AGENTS.md）；消化后以人工分析报告入库

LLM_URL = os.environ.get("OKB_LLM_BASE_URL", "http://llm-gw.jd.local/v1") + "/chat/completions"
LLM_KEY = os.environ.get("OKB_LLM_API_KEY") or os.environ.get("OKB_LLM_KEY", "")
MODEL = os.environ.get("OKB_LLM_MODEL", "GLM-5.2-local-joybuilder")

SYSTEM = """你是一名基础设施故障知识工程师。你手上只有一份《故障字典》（服务器域）与《观测族与判别要点》（见下）。
任务：把给定的监控告警规则表达式映射到字典中的 stable_code。

规则：
1. 只能使用字典中出现过的 stable_code，不得发明码
2. 无法判断或字典没有对应故障类型时，必须回答 "unmapped"，不许猜
3. 表达式中的指标名/算子/阈值是观测实现细节，你判断的是它观测的物理故障现象
4. 每条给 top 候选（最多 3 个，按可能性排序）与置信度

输出：仅输出 JSON 数组，每项 {\"id\": <id>, \"code\": "<stable_code 或 unmapped>", \"candidates\": ["..."], \"confidence\": 0-1}

===== 故障字典（服务器域）=====\n%s\n\n===== 观测族与判别要点 =====\n%s\n""" % (open(DICT_MD).read(), open(OG_MD).read())


def load_dict_codes():
    return set(re.findall(r"^\|\s*`([a-z0-9_.]+)`", open(DICT_MD).read(), re.M))


def call_llm(items):
    body = json.dumps({
        "model": MODEL, "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "请映射以下表达式：\n" + json.dumps(
                [{"id": x["strategy_id"], "expr": x["signature"]} for x in items],
                ensure_ascii=False)},
        ],
    }).encode()
    req = urllib.request.Request(LLM_URL, data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + LLM_KEY})
    with urllib.request.urlopen(req, timeout=600) as r:
        resp = json.load(r)
    content = resp["choices"][0]["message"]["content"]
    m = re.search(r"\[.*\]", content, re.S)
    return json.loads(m.group(0)) if m else []


def main():
    DICT = load_dict_codes()
    src = json.load(open(MAP_JSON))
    gap = src["unmapped"]["adapter_gap"]
    print(f"考题 {len(gap)} 条（adapter_gap 桶），考生模型 {MODEL}，字典 {len(DICT)} 码")

    answers = []
    B = 4  # thinking 模型每条约 30-40s 思考，批大必超时（16 条/批实测断连）
    for i in range(0, len(gap), B):
        batch = gap[i:i + B]
        print(f"batch {i // B + 1}/{(len(gap) + B - 1) // B} ({len(batch)} 条)...", flush=True)
        for attempt in (1, 2):  # 断连重试一次
            try:
                answers.extend(call_llm(batch))
                break
            except Exception as e:
                print(f"  batch fail (attempt {attempt}): {e!r}", flush=True)
                if attempt == 2:
                    raise
                time.sleep(3)
        time.sleep(1)
    ans = {a["id"]: a for a in answers}

    rows, stats = [], {"adapter_gap_confirmed": 0, "dict_gap_candidate": 0, "violation": 0}
    for x in gap:
        a = ans.get(x["strategy_id"], {})
        code = a.get("code", "unmapped")
        row = {
            "strategy_id": x["strategy_id"], "fault_type": x["fault_type"],
            "signature": x["signature"], "mech_reason": x["reason"],
            "llm_code": code, "candidates": a.get("candidates", []),
            "confidence": a.get("confidence"),
        }
        if code != "unmapped" and code not in DICT:
            stats["violation"] += 1
            row["verdict"] = "violation_invented_code"
        elif code != "unmapped":
            stats["adapter_gap_confirmed"] += 1
            row["verdict"] = "adapter_gap_confirmed"
        else:
            stats["dict_gap_candidate"] += 1
            row["verdict"] = "dict_gap_candidate"
        rows.append(row)

    out = {
        "exam": "adapter_gap-闭卷",
        "model": MODEL,
        "dict_baseline": "故障字典-服务器.md（146 码）",
        "date": time.strftime("%Y-%m-%d"),
        "counts": {**stats, "total": len(gap)},
        "items": rows,
    }
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    print(f"\n===== 考试结果（{len(gap)} 条）=====")
    print(f"adapter_gap_confirmed（码在、规则没写）: {stats['adapter_gap_confirmed']}")
    print(f"dict_gap_candidate（LLM 也找不到码）: {stats['dict_gap_candidate']}")
    print(f"violation（发明码——纪律违规单独计）: {stats['violation']}")
    print(f"输出 → {OUT}")


if __name__ == "__main__":
    main()
