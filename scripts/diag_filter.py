#!/usr/bin/env python3
"""Diagnose how live CMS sources answer year / area / class filter params."""
import json
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
MAX_PAGES_TO_SCAN = 5


def fetch(api, params):
    sep = "&" if "?" in api else "?"
    url = api + sep + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read(3_000_000).decode("utf-8", "replace"))


def info(label, data):
    lst = (data or {}).get("list") or []
    years = {}
    for item in lst[:30]:
        y = str(item.get("vod_year", ""))[:4]
        years[y] = years.get(y, 0) + 1
    print(f"  {label:<28} pagecount={(data or {}).get('pagecount')} total={(data or {}).get('total')} "
          f"items={len(lst)} years={years}", flush=True)
    return lst


def main():
    live = json.loads((ROOT / "sources" / "live.json").read_text(encoding="utf-8"))
    targets = live[:5]
    for extra in [
        {"key": "ffzy", "name": "非凡", "api": "https://cj.ffzyapi.com/api.php/provide/vod/"},
        {"key": "lzi", "name": "量子", "api": "https://cj.lziapi.com/api.php/provide/vod/"},
    ]:
        if not any(t["key"] == extra["key"] for t in targets):
            targets.append(extra)

    for src in targets:
        api = src["api"]
        print(f"\n=== {src['name']} ({src['key']}) {api}", flush=True)
        try:
            classes = (fetch(api, {"ac": "list"}) or {}).get("class") or []
            print("  classes:", [(c.get("type_id"), c.get("type_name")) for c in classes[:12]], flush=True)
            base = fetch(api, {"ac": "detail", "pg": "1"})
            items = info("baseline", base)
            print("  baseline sample:", [
                {k: v.get(k) for k in ("vod_name", "vod_year", "vod_area", "type_name", "vod_class", "vod_remarks")}
                for v in items[:3]
            ], flush=True)

            y2026 = info("year=2026", fetch(api, {"ac": "detail", "pg": "1", "year": "2026"}))
            combo = info("year=2026&class=动作", fetch(api, {"ac": "detail", "pg": "1", "year": "2026", "class": "动作"}))
            print("  combo sample:", [
                {k: v.get(k) for k in ("vod_name", "vod_year", "vod_area", "type_name", "vod_class")}
                for v in combo[:3]
            ], flush=True)
            info("year=2026&class=动作片", fetch(api, {"ac": "detail", "pg": "1", "year": "2026", "class": "动作片"}))
            info("class=动作", fetch(api, {"ac": "detail", "pg": "1", "class": "动作"}))
            info("area=大陆", fetch(api, {"ac": "detail", "pg": "1", "area": "大陆"}))
            info("area=中国大陆", fetch(api, {"ac": "detail", "pg": "1", "area": "中国大陆"}))

            # 扫描前 N 页，统计 2026 条目里有多少带“动作”
            scan_hits = []
            scan_total_2026 = 0
            for pg in range(1, MAX_PAGES_TO_SCAN + 1):
                page = fetch(api, {"ac": "detail", "pg": str(pg)})
                for v in (page or {}).get("list") or []:
                    if str(v.get("vod_year", ""))[:4] == "2026":
                        scan_total_2026 += 1
                        blob = " ".join(str(v.get(k) or "") for k in ("type_name", "vod_class", "vod_name"))
                        if "动作" in blob:
                            scan_hits.append({k: v.get(k) for k in ("vod_name", "type_name", "vod_class", "vod_area")})
            print(f"  first {MAX_PAGES_TO_SCAN} pages: 2026 items={scan_total_2026}, "
                  f"with 动作 in type_name/vod_class/name={len(scan_hits)}", flush=True)
            print("  hits sample:", scan_hits[:5], flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"  ERROR {type(exc).__name__}: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
