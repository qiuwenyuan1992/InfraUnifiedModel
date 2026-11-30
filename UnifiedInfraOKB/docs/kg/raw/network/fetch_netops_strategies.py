#!/usr/bin/env python3
"""抓取 netops event-strategy-main 全量策略（网络域策略池）。
来源：http://netops.jd.local/api/v1/event-strategy-main/search（POST 分页，与 cloudbee 同构接口、独立实例）
用途：网络域策略池重抓批次（首轮 2026-11-19，312 条）。
纪律：原样保存（只进不改）——按批次日期命名，不覆盖首批；fetch_meta.json 为批次列表，重抓追加登记。
"""
import json
import os
import time
import urllib.request

API = "http://netops.jd.local/api/v1/event-strategy-main/search"
PAGE_SIZE = 50
BASE = os.path.dirname(os.path.abspath(__file__))
BATCH = time.strftime("%Y-%m-%d")
OUT = os.path.join(BASE, f"netops_strategies_{BATCH}.json")
META = os.path.join(BASE, "fetch_meta.json")


def fetch_page(page_index):
    body = json.dumps({"pageIndex": page_index, "pageSize": PAGE_SIZE}).encode()
    req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    first = fetch_page(1)
    total = first["data"]["count"]
    all_items = list(first["data"]["list"])
    print(f"total={total}, got {len(all_items)}")
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    for page in range(2, pages + 1):
        time.sleep(0.5)  # 控制速率，避免压力
        resp = fetch_page(page)
        items = resp["data"]["list"]
        if not items:
            print(f"page {page}: empty, stop")
            break
        all_items.extend(items)
        print(f"page {page}/{pages}: +{len(items)} (cum {len(all_items)})")
    # 按 id 去重（防御翻页重叠）
    seen = {}
    for it in all_items:
        seen[it["id"]] = it
    items = sorted(seen.values(), key=lambda x: x["id"])
    with open(OUT, "w") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    # 批次登记：fetch_meta.json 为批次列表，重抓追加（旧批次不丢；首批未留 meta 由分析报告补记）
    record = {
        "source": API,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "total_reported": total,
        "total_fetched": len(items),
        "page_size": PAGE_SIZE,
        "file": os.path.basename(OUT),
    }
    batches = []
    if os.path.exists(META):
        try:
            with open(META) as f:
                loaded = json.load(f)
            batches = loaded if isinstance(loaded, list) else [loaded]
        except (json.JSONDecodeError, OSError):
            batches = []
    batches.append(record)
    with open(META, "w") as f:
        json.dump(batches, f, ensure_ascii=False, indent=2)
    print(f"saved {len(items)} -> {OUT}")


if __name__ == "__main__":
    main()
