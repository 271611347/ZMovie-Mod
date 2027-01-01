#!/usr/bin/env python3
"""Probe t=<genre class id> combined with year / area params."""
import json
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"


def fetch(api, params):
    sep = "&" if "?" in api else "?"
    url = api + sep + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
    with urllib.request.urlopen(req, timeout=18) as resp:
        return json.loads(resp.read(3_000_000).decode("utf-8", "replace"))


def show(api, label, params):
    try:
        d = fetch(api, params)
        lst = d.get("list") or []
        print(f"  {label:<34} pagecount={d.get('pagecount')} total={d.get('total')} "
              f"items={len(lst)} first={[v.get('vod_name') for v in lst[:3]]}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"  {label:<34} ERR {type(exc).__name__} {exc}", flush=True)


def main():
    live = json.loads((ROOT / "sources" / "live.json").read_text(encoding="utf-8"))[:5]
    live += [
        {"key": "ffzy", "name": "非凡", "api": "https://cj.ffzyapi.com/api.php/provide/vod/"},
        {"key": "lzi", "name": "量子", "api": "https://cj.lziapi.com/api.php/provide/vod/"},
    ]
    for src in live:
        api = src["api"]
        classes = (fetch(api, {"ac": "list"}) or {}).get("class") or []
        action = next((c for c in classes if str(c.get("type_name", "")) in ("动作片", "动作")), None)
        if not action:
            print(f"=== {src['name']} no action class", flush=True)
            continue
        tid = str(action["type_id"])
        print(f"\n=== {src['name']} action t={tid} ({action['type_name']})", flush=True)
        show(api, "t only", {"ac": "detail", "t": tid, "pg": "1"})
        show(api, "t + year=2026", {"ac": "detail", "t": tid, "pg": "1", "year": "2026"})
        show(api, "t + year=2025", {"ac": "detail", "t": tid, "pg": "1", "year": "2025"})
        show(api, "t + year=2026 + area=大陆", {"ac": "detail", "t": tid, "pg": "1", "year": "2026", "area": "大陆"})
        show(api, "t + year=2026 + area=中国大陆", {"ac": "detail", "t": tid, "pg": "1", "year": "2026", "area": "中国大陆"})
        show(api, "t + class=动作", {"ac": "detail", "t": tid, "pg": "1", "class": "动作"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
