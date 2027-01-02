#!/usr/bin/env python3
"""Probe the candidate CMS collection APIs and keep the ones that still answer.

Outputs:
  sources/live.json   - verified sources, fastest first (consumed by mod/apply.py)
  sources/status.md   - human readable report of the last probe run

Exit code is always 0 (a dead source is data, not a build failure).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES = ROOT / "sources" / "candidates.json"
LIVE = ROOT / "sources" / "live.json"
STATUS = ROOT / "sources" / "status.md"

UA = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
MIN_CLASSES = 4
KEEP = 10
TIMEOUT = 12


def build_url(api: str, params: dict) -> str:
    sep = "&" if "?" in api else "?"
    return api + sep + urllib.parse.urlencode(params)


def get_json(url: str):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json,text/plain,*/*",
    })
    start = time.time()
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        raw = resp.read(2_000_000)
        elapsed = int((time.time() - start) * 1000)
    text = raw.decode("utf-8", "replace").strip()
    if not text:
        raise ValueError("empty body")
    if not text.startswith("{"):
        text = text[text.find("{"):] if "{" in text else text
    return json.loads(text), elapsed, len(raw)


def probe(entry: dict) -> dict:
    result = {
        "key": entry.get("key", ""),
        "name": entry.get("name", ""),
        "api": entry.get("api", ""),
        "ok": False,
        "latency_ms": 0,
        "classes": 0,
        "items": 0,
        "reason": "",
    }
    try:
        listing, _, _ = get_json(build_url(result["api"], {"ac": "list"}))
        classes = listing.get("class") or listing.get("classes") or []
        if not isinstance(classes, list) or len(classes) < MIN_CLASSES:
            result["reason"] = f"classes={len(classes) if isinstance(classes, list) else 0}"
            return result
        result["classes"] = len(classes)

        detail, elapsed, _ = get_json(build_url(result["api"], {"ac": "detail", "pg": "1"}))
        items = detail.get("list") or []
        if not isinstance(items, list) or len(items) < 1:
            result["reason"] = "ac=detail empty"
            return result
        result["items"] = len(items)
        result["latency_ms"] = elapsed
        result["ok"] = True
    except urllib.error.HTTPError as exc:
        result["reason"] = f"http {exc.code}"
    except Exception as exc:  # noqa: BLE001
        result["reason"] = f"{type(exc).__name__}: {str(exc)[:80]}"
    return result


def main() -> int:
    candidates = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(probe, candidates))

    prev_keys = []
    if LIVE.is_file():
        try:
            prev_keys = [x.get("key") for x in json.loads(LIVE.read_text(encoding="utf-8"))]
        except Exception:  # noqa: BLE001
            prev_keys = []
    order = {k: i for i, k in enumerate(prev_keys)}
    # 上一轮已收录且仍存活的源优先保留（按原顺序），其余按延迟补位，避免延迟抖动导致列表来回翻动
    ok_results = [r for r in results if r["ok"]]
    ok_results.sort(key=lambda r: (0 if r["key"] in order else 1, order.get(r["key"], 0), r["latency_ms"]))
    alive = ok_results[:KEEP]
    live_payload = [
        {
            "key": r["key"],
            "name": r["name"],
            "api": r["api"],
            "latency_ms": r["latency_ms"],
            "classes": r["classes"],
        }
        for r in alive
    ]
    LIVE.write_text(json.dumps(live_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# 采集源探活结果",
        "",
        f"- 候选：{len(results)}，可用：{len(alive)}（保留最快 {KEEP} 个）",
        f"- 探活时间戳：{int(time.time())}",
        "",
        "| 站点 | key | 状态 | 延迟 ms | 分类数 | 首页条数 | 备注 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in sorted(results, key=lambda x: (not x["ok"], x["latency_ms"])):
        lines.append(
            f"| {r['name']} | {r['key']} | {'ok' if r['ok'] else 'fail'} | {r['latency_ms']} | "
            f"{r['classes']} | {r['items']} | {r['reason']} |"
        )
    STATUS.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"alive {len(alive)}/{len(results)}")
    for r in alive:
        print(f"  ok  {r['key']:<8} {r['latency_ms']:>5}ms  {r['api']}")
    for r in results:
        if not r["ok"]:
            print(f"  bad {r['key']:<8} {r['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
