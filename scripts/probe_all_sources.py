#!/usr/bin/env python3
"""Print category/class inventory for every built-in CMS source."""
import json
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
EXTRA = [
    {"key": "ffzy", "name": "非凡", "api": "https://cj.ffzyapi.com/api.php/provide/vod/"},
    {"key": "lzi", "name": "量子", "api": "https://cj.lziapi.com/api.php/provide/vod/"},
    {"key": "bfzy", "name": "暴风", "api": "https://bfzyapi.com/api.php/provide/vod/"},
]


def fetch(api, params):
    sep = "&" if "?" in api else "?"
    url = api + sep + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
    with urllib.request.urlopen(req, timeout=18) as resp:
        return json.loads(resp.read(3_000_000).decode("utf-8", "replace"))


def main():
    live = json.loads((ROOT / "sources" / "live.json").read_text(encoding="utf-8"))
    seen = {s["api"].rstrip("/") for s in live}
    sources = list(live)
    for extra in EXTRA:
        if extra["api"].rstrip("/") not in seen:
            sources.append(extra)
    print("total sources:", len(sources), flush=True)
    for src in sources:
        api = src["api"]
        try:
            classes = (fetch(api, {"ac": "list"}) or {}).get("class") or []
            names = [(str(c.get("type_id")), str(c.get("type_name"))) for c in classes]
            movie = next((c for c in classes if "电影" in str(c.get("type_name", ""))), None)
            tv = next((c for c in classes if any(k in str(c.get("type_name", "")) for k in ("连续剧", "电视剧", "国产剧"))), None)
            genres = [n for n in names if n[1].endswith(("片", "剧")) is False and any(k in n[1] for k in ("动作", "喜剧", "犯罪", "悬疑", "科幻", "爱情"))]
            movie_pc = tv_pc = -1
            if movie:
                movie_pc = (fetch(api, {"ac": "detail", "t": str(movie["type_id"]), "pg": "1"}) or {}).get("pagecount")
            if tv:
                tv_pc = (fetch(api, {"ac": "detail", "t": str(tv["type_id"]), "pg": "1"}) or {}).get("pagecount")
            print(f"{src['key']:<6} {src['name']:<10} classes={len(classes)} movie={movie and (movie['type_id'], movie['type_name'], movie_pc)} "
                  f"tv={tv and (tv['type_id'], tv['type_name'], tv_pc)} genres={genres[:8]}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"{src['key']:<6} ERROR {type(exc).__name__}: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
