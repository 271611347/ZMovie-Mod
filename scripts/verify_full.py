#!/usr/bin/env python3
"""Verify the app's filter pipeline returns EVERY matching item.

For each (source, category, selection) this mirrors the v338 app algorithm
(genre->category-id redirect, per-dim pagecount honor probe, 8-page windows,
strict year/area + tri-state type matching) and compares the result against a
ground-truth scan of the whole effective category without params.
"""
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
CACHE = {}
YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")
SPLIT = re.compile(r"[\s/|,，、;；·]+")
MAX_YEAR = 2028
WORKERS = 24

AREA_ALIASES = [
    ["香港", "香港", "港", "粤语", "广东话", "hongkong", "hk"],
    ["台湾", "台湾", "台", "闽南语", "台语", "taiwan"],
    ["大陆", "大陆", "中国大陆", "中国", "内地", "国产", "国语", "普通话", "汉语", "中文", "华语", "china", "mainland"],
    ["美国", "美国", "美", "英语", "英文", "usa", "united states", "america"],
    ["韩国", "韩国", "韩", "韩语", "韩文", "korea"],
    ["日本", "日本", "日", "日语", "日文", "japan"],
    ["泰国", "泰国", "泰", "泰语", "thailand"],
    ["英国", "英国", "英", "英剧", "uk", "britain"],
    ["法国", "法国", "法", "法语", "france"],
    ["德国", "德国", "德", "德语", "germany"],
    ["印度", "印度", "印", "印地语", "india"],
    ["俄罗斯", "俄罗斯", "俄", "俄语", "russia"],
    ["加拿大", "加拿大", "加", "canada"],
    ["澳大利亚", "澳大利亚", "澳洲", "澳", "australia"],
]
TYPE_ALIASES = [
    ["动作", "动作", "武打", "功夫", "武侠", "action"],
    ["喜剧", "喜剧", "搞笑", "幽默", "comedy"],
    ["爱情", "爱情", "言情", "恋爱", "romance", "love"],
    ["科幻", "科幻", "未来", "sci-fi", "scifi", "science fiction"],
    ["恐怖", "恐怖", "惊悚", "鬼片", "灵异", "horror", "thriller"],
    ["剧情", "剧情", "文艺", "家庭", "drama"],
    ["动画", "动画", "动漫", "番剧", "国漫", "日漫", "animation", "anime", "cartoon"],
    ["悬疑", "悬疑", "推理", "悬念", "mystery", "suspense"],
    ["犯罪", "犯罪", "罪案", "警匪", "crime"],
    ["战争", "战争", "军事", "历史", "war"],
    ["奇幻", "奇幻", "魔幻", "玄幻", "fantasy"],
    ["冒险", "冒险", "探险", "adventure"],
    ["武侠", "武侠", "功夫", "古装武侠", "wuxia", "kungfu"],
    ["古装", "古装", "古代", "宫廷", "costume"],
    ["纪录片", "纪录片", "纪录", "纪实", "documentary"],
    ["综艺", "综艺", "真人秀", "脱口秀", "晚会", "variety", "talk show"],
    ["短剧", "短剧", "微短剧", "爽剧", "short drama"],
    ["音乐", "音乐", "歌舞", "唱作", "music"],
]
CATEGORY_ONLY = set("""
电影 电视剧 连续剧 剧集 剧场 综艺 娱乐 真人秀 动漫 动画 番剧 纪录片 记录片 纪录 纪实
国产剧 内地剧 大陆剧 香港剧 港剧 台湾剧 台剧 日本剧 日剧 韩国剧 韩剧 欧美剧 海外剧 泰国剧
国产动漫 大陆动漫 日韩动漫 欧美动漫 港台动漫 日本动漫 大陆综艺 港台综艺 日韩综艺 欧美综艺 海外综艺
电影解说 影视解说
""".split())


def fetch(api, params):
    key = (api, tuple(sorted(params.items())))
    if key in CACHE:
        return CACHE[key]
    sep = "&" if "?" in api else "?"
    url = api + sep + urllib.parse.urlencode(params)
    last = None
    for _ in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read(3_000_000).decode("utf-8", "replace"))
            CACHE[key] = data
            return data
        except Exception as exc:  # noqa: BLE001
            last = exc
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


def aliases_for(groups, want):
    for g in groups:
        if g[0] == want:
            return g
    return [want]


def match_dim(v, key, want):
    if not want:
        return None
    if key == "client_year":
        y = release_year(v)
        if y <= 0:
            return False
        if want == "更早":
            return y < 2010
        return y == int(want)
    if key == "client_area":
        cands = [t for t in tokens(v.get("vod_area")) if t.lower() not in ("#", "-", "0", "null", "未知", "其他")]
        if not cands:
            cands = []
            for src in tokens(v.get("type_name")) + tokens(v.get("vod_lang")):
                low = src.lower()
                for g in AREA_ALIASES:
                    if any(a.lower() in low for a in g[1:]):
                        if g[0] not in cands:
                            cands.append(g[0])
                        break
        if not cands:
            return False
        for c in cands:
            low = c.lower()
            if want == "大陆" and any(s in low for s in ("台湾", "香港", "澳门")):
                continue
            for alias in aliases_for(AREA_ALIASES, want):
                if alias.lower() in low:
                    return True
        return False
    if key == "client_type":
        tks = tokens(v.get("type_name")) + tokens(v.get("vod_class"))
        if not tks:
            return None
        if not any(t not in CATEGORY_ONLY for t in tks):
            return None
        for alias in aliases_for(TYPE_ALIASES, want):
            for t in tks:
                if alias.lower() in t.lower():
                    return True
        return False
    return None


def resolve_genre(classes, want):
    for suffix in ("片", "剧", ""):
        for c in classes:
            if str(c.get("type_name", "")) == want + suffix:
                return str(c["type_id"])
    for c in classes:
        if want in str(c.get("type_name", "")):
            return str(c["type_id"])
    if want in ("动画", "动漫"):
        for c in classes:
            if "动漫" in str(c.get("type_name", "")):
                return str(c["type_id"])
    return None


def fetch_all_pages(api, params, pagecount):
    def one(pg):
        d = fetch(api, dict(params, pg=str(pg)))
        return d.get("list") or []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        pages = list(pool.map(one, range(1, pagecount + 1)))
    items = []
    seen = set()
    for page in pages:
        for v in page:
            key = str(v.get("vod_id"))
            if key not in seen:
                seen.add(key)
                items.append(v)
    return items


def verify(api, label, selection, want_area=False):
    classes = (fetch(api, {"ac": "list"}) or {}).get("class") or []
    movie = next((c for c in classes if "电影" in str(c.get("type_name", ""))), None)
    if not movie:
        print(f"== {label}: no movie class", flush=True)
        return
    genre_id = resolve_genre(classes, selection["client_type"]) if selection.get("client_type") else None
    effective_t = genre_id if genre_id else str(movie["type_id"])
    redirected = genre_id is not None

    plain = fetch(api, {"ac": "detail", "t": effective_t, "pg": "1", "pagesize": "100"})
    plain_pc = int(plain.get("pagecount") or 1)

    cms_params = {}
    honored = {}
    for dim, param in (("client_year", "year"), ("client_area", "area")):
        want = selection.get(dim)
        if not want:
            continue
        pc = int((fetch(api, {"ac": "detail", "t": effective_t, "pg": "1", "pagesize": "100", param: want})
                  or {}).get("pagecount") or 0)
        honored[dim] = pc > 0 and pc < plain_pc
        if honored[dim]:
            cms_params[param] = want

    client_only = {}
    for dim in ("client_year", "client_area", "client_type"):
        want = selection.get(dim)
        if not want:
            continue
        if dim == "client_type" and redirected:
            continue
        if dim in honored and honored[dim]:
            continue
        client_only[dim] = want

    probe = fetch(api, {"ac": "detail", "t": effective_t, "pg": "1",
                        "pagesize": "100", **cms_params})
    pc_with = int(probe.get("pagecount") or 1)
    if client_only:
        app_items = fetch_all_pages(api, {"ac": "detail", "t": effective_t, "pagesize": "100", **cms_params}, pc_with)
        app_items = [v for v in app_items if all(match_dim(v, k, w) is not False for k, w in client_only.items())]
    else:
        app_items = fetch_all_pages(api, {"ac": "detail", "t": effective_t, "pagesize": "100", **cms_params}, pc_with)

    truth_all = fetch_all_pages(api, {"ac": "detail", "t": effective_t, "pagesize": "100"}, plain_pc)
    truth = []
    for v in truth_all:
        ok = True
        for dim in ("client_year", "client_area", "client_type"):
            want = selection.get(dim)
            if not want:
                continue
            if dim == "client_type" and redirected:
                continue
            if match_dim(v, dim, want) is False:
                ok = False
                break
        if ok:
            truth.append(v)

    app_ids = {str(v.get("vod_id")) for v in app_items}
    truth_ids = {str(v.get("vod_id")) for v in truth}
    missing = [v for v in truth if str(v.get("vod_id")) not in app_ids]
    extra = [v for v in app_items if str(v.get("vod_id")) not in truth_ids]
    print(f"== {label}: t={effective_t} redirected={redirected} honored={honored} "
          f"clientOnly={list(client_only)} plain_pc={plain_pc} pc_with={pc_with}", flush=True)
    print(f"   app={len(app_items)} truth={len(truth)} missing={len(missing)} extra={len(extra)}", flush=True)
    if missing:
        print("   missing sample:", [
            {k: v.get(k) for k in ("vod_name", "vod_year", "vod_area", "type_name", "vod_class")}
            for v in missing[:5]], flush=True)
    if extra:
        print("   extra sample:", [
            {k: v.get(k) for k in ("vod_name", "vod_year", "vod_area", "type_name", "vod_class")}
            for v in extra[:5]], flush=True)


def main():
    live = json.loads((ROOT / "sources" / "live.json").read_text(encoding="utf-8"))[:5]
    live += [
        {"key": "ffzy", "name": "非凡", "api": "https://cj.ffzyapi.com/api.php/provide/vod/"},
        {"key": "lzi", "name": "量子", "api": "https://cj.lziapi.com/api.php/provide/vod/"},
    ]
    sel = {"client_year": "2026", "client_type": "动作"}
    sel_area = {"client_year": "2026", "client_area": "大陆", "client_type": "动作"}
    sel_crime = {"client_year": "2026", "client_type": "犯罪"}
    for src in live:
        api = src["api"]
        try:
            verify(api, f"{src['name']} 电影 2026+动作", sel, want_area=False)
            if src["key"] in ("ffzy", "lzi"):
                verify(api, f"{src['name']} 电影 2026+大陆+动作", sel_area, want_area=True)
            if src["key"] == "jszy":
                verify(api, f"{src['name']} 电影 2026+犯罪(无题材分类)", sel_crime, want_area=False)
        except Exception as exc:  # noqa: BLE001
            print(f"== {src['name']} ERROR {type(exc).__name__}: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
