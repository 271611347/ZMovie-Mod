#!/usr/bin/env python3
"""Live probe for one source + one filter combo: app-sim result vs ground truth.

Usage defaults probe hongniuzy2 with 2026+香港+动作 (the combo from user report).
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
API = "https://www.hongniuzy2.com/api.php/provide/vod/"
YEAR = "2026"
AREA = "香港"
TYPE = "动作"
CACHE = {}
YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")
SPLIT = re.compile(r"[\s/|,，、;；·]+")
MAX_YEAR = 2028


def fetch(api, params):
    key = (api, tuple(sorted(params.items())))
    if key in CACHE:
        return CACHE[key]
    url = api + ("&" if "?" in api else "?") + urllib.parse.urlencode(params)
    last = None
    for a in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read(3_000_000).decode("utf-8", "replace"))
            CACHE[key] = data
            return data
        except Exception as exc:  # noqa: BLE001
            last = exc
            import time
            time.sleep(1 + a)
    raise last


def tokens(text):
    if not text:
        return []
    out = []
    for p in SPLIT.split(str(text)):
        p = p.strip()
        if p and p not in out:
            out.append(p)
    return out


def release_year(v):
    try:
        y = int(v.get("vod_year") or 0)
        if 1900 < y <= MAX_YEAR:
            return y
    except ValueError:
        pass
    for text in (v.get("vod_name"), v.get("vod_remarks")):
        for m in YEAR_RE.finditer(str(text or "")):
            y = int(m.group(1))
            if 1950 <= y <= MAX_YEAR:
                return y
    return 0


def match_year(v, want):
    y = release_year(v)
    if y <= 0:
        return False
    return y == int(want)


def match_area(v, want):
    cands = tokens(v.get("vod_area"))
    low_set = [c.lower() for c in cands]
    if want == "香港":
        return any(("香港" in c) or ("hk" == c) or ("hongkong" in c) for c in low_set)
    return any(want.lower() in c for c in low_set)


def match_type(v, want):
    tks = tokens(v.get("type_name")) + tokens(v.get("vod_class"))
    return any(want in t for t in tks)


def main():
    classes = (fetch(API, {"ac": "list"}) or {}).get("class") or []
    genre = next((str(c["type_id"]) for c in classes if str(c.get("type_name", "")) in ("动作片", "动作")), None)
    movie = next((str(c["type_id"]) for c in classes if "电影" in str(c.get("type_name", ""))), None)
    print("classes:", [(c.get("type_id"), c.get("type_name")) for c in classes][:16], flush=True)
    t_eff = genre or movie

    plain_pc = int((fetch(API, {"ac": "detail", "t": t_eff, "pg": "1", "pagesize": "100"}) or {}).get("pagecount") or 0)
    area_pc = int((fetch(API, {"ac": "detail", "t": t_eff, "pg": "1", "pagesize": "100", "area": AREA}) or {}).get("pagecount") or 0)
    print(f"t={t_eff} plain_pc={plain_pc} area_pc={area_pc} area_honored={0 < area_pc < plain_pc}", flush=True)

    params = {"ac": "detail", "t": t_eff, "pagesize": "100"}
    if 0 < area_pc < plain_pc:
        params["area"] = AREA
    pc = int((fetch(API, dict(params, pg="1")) or {}).get("pagecount") or 0)

    def one(pg):
        return (fetch(API, dict(params, pg=str(pg))) or {}).get("list") or []
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = list(pool.map(one, range(1, pc + 1)))
    items, seen = [], set()
    for page in pages:
        for v in page:
            k = str(v.get("vod_id"))
            if k not in seen:
                seen.add(k)
                items.append(v)

    app = [v for v in items
           if match_year(v, YEAR) and match_area(v, AREA) and match_type(v, TYPE)]

    # truth: 全分类扫描（不带参数）后按同一严格条件过滤
    all_items = fetch_all(t_eff, plain_pc)
    truth = [v for v in all_items
             if match_year(v, YEAR) and match_area(v, AREA) and match_type(v, TYPE)]

    def brief(v):
        return {k: v.get(k) for k in ("vod_id", "vod_name", "vod_year", "vod_area", "type_name", "vod_class", "vod_pic")}

    print(f"pages={pc} scanned={len(items)} app={len(app)} truth={len(truth)}", flush=True)
    print("app items:")
    for v in app:
        print("  ", json.dumps(brief(v), ensure_ascii=False)[:220], flush=True)
    app_ids = {str(v.get("vod_id")) for v in app}
    miss = [v for v in truth if str(v.get("vod_id")) not in app_ids]
    print(f"missing={len(miss)}")
    for v in miss:
        print("  MISS", json.dumps(brief(v), ensure_ascii=False)[:220], flush=True)
    # 近重复检测：同名不同 id
    by_name = {}
    for v in items:
        by_name.setdefault(str(v.get("vod_name")), []).append(str(v.get("vod_id")))
    dups = {n: ids for n, ids in by_name.items() if len(ids) > 1}
    print(f"duplicate-name entries in category: {len(dups)}")
    for n, ids in list(dups.items())[:10]:
        print("  DUP", n, ids, flush=True)


def fetch_all(t, pc):
    def one(pg):
        return (fetch(API, {"ac": "detail", "t": str(t), "pg": str(pg), "pagesize": "100"}) or {}).get("list") or []
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = list(pool.map(one, range(1, pc + 1)))
    items, seen = [], set()
    for page in pages:
        for v in page:
            k = str(v.get("vod_id"))
            if k not in seen:
                seen.add(k)
                items.append(v)
    return items


if __name__ == "__main__":
    sys.exit(main())
