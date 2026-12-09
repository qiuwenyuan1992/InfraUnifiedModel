#!/usr/bin/env python3
"""直接从三个告警策略接口抓取全量原始规则。"""

import argparse
import datetime as dt
import hashlib
import json
import time
import subprocess
import urllib.request
from pathlib import Path


SOURCES = {
    "cloudbee": {
        "api": "http://cloudbee-api.jd.local/api/v1/event-strategy-main/search",
        "filters": {},
    },
    "netops": {
        "api": "http://netops.jd.local/api/v1/event-strategy-main/search",
        "filters": {},
    },
    "dci": {
        "api": "http://dci-api.prism.jd.local/api/v1/event-strategy-main/search",
        "filters": {"category": ["dci_normal"], "strategyName": "", "level": [], "strategyType": -1},
    },
}


def request_page(url, filters, page_index, page_size, timeout):
    body = json.dumps(
        {"pageIndex": page_index, "pageSize": page_size, **filters}
    ).encode()
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("list"), list):
        raise ValueError(f"{url} 第 {page_index} 页响应缺少 data.list")
    total = data.get("count")
    if not isinstance(total, int):
        raise ValueError(f"{url} 第 {page_index} 页响应缺少整数 data.count")
    return total, data["list"]


def git_commit():
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def fetch_source(name, page_size, timeout, sleep_seconds):
    source = SOURCES[name]
    total, rows = request_page(source["api"], source["filters"], 1, page_size, timeout)
    expected_pages = (total + page_size - 1) // page_size
    seen = {row["id"] for row in rows}
    for page_index in range(2, expected_pages + 1):
        time.sleep(sleep_seconds)
        _, page_rows = request_page(source["api"], source["filters"], page_index, page_size, timeout)
        if not page_rows:
            raise ValueError(f"{url} 第 {page_index} 页为空，但接口声明还有数据")
        duplicate = seen.intersection(row["id"] for row in page_rows)
        if duplicate:
            raise ValueError(f"{url} 第 {page_index} 页出现重复策略 ID {duplicate}")
        rows.extend(page_rows)
        seen.update(row["id"] for row in page_rows)
    if len(rows) != total:
        raise ValueError(f"{url} 抓取 {len(rows)} 条，接口报告 {total} 条")
    return rows, total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=sorted(SOURCES), action="append")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).parents[1] / "generated/raw")
    parser.add_argument("--page-size", type=int, default=50)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--sleep-seconds", type=float, default=0.5)
    args = parser.parse_args()

    source_names = args.source or list(SOURCES)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    fetched_at = dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")
    meta_path = args.out_dir / "fetch_meta.json"
    batches = json.loads(meta_path.read_text()) if meta_path.exists() else []

    for name in source_names:
        print(f"抓取 {name} ...")
        rows, total = fetch_source(name, args.page_size, args.timeout, args.sleep_seconds)
        file_name = f"{name}_strategies_{fetched_at.replace(':', '').replace('+', '_')}.json"
        snapshot_path = args.out_dir / file_name
        snapshot_path.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        batches = [batch for batch in batches if batch["source_system"] != name]
        batches.append(
            {
                "source_system": name,
                "api": SOURCES[name]["api"],
                "query_filters": SOURCES[name]["filters"],
                "fetch_script_commit": git_commit(),
                "raw_sha256": hashlib.sha256(snapshot_path.read_bytes()).hexdigest(),
                "fetched_at": fetched_at,
                "total_reported": total,
                "total_fetched": len(rows),
                "page_size": args.page_size,
                "file": file_name,
            }
        )
        print(f"{name}: {len(rows)}/{total} 条，写入 {snapshot_path}")

    meta_path.write_text(json.dumps(batches, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"批次登记写入 {meta_path}")


if __name__ == "__main__":
    main()
