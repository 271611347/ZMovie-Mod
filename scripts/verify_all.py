#!/usr/bin/env python3
"""Deep verification: every built-in source + every CMS source from the config library.

For each source we mirror the v338 app pipeline (genre->class-id redirect, per-dim
pagecount honor probe, 8-page UI windows, strict year/area + tri-state type) and
compare against a ground-truth full scan of the effective category.
Exit code 1 if any combo shows missing / extra items.
"""
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
CACHE = {}
WORKERS = 4
TIMEOUT = 20
MAX_FULL_SCAN_PAGES = 8000
MAX_TV_SCAN_PAGES = 1500

CONFIG_URLS = [
    "https://ysc.tengxuntaobao.win/",
    "https://9877.kstore.space/sun.json",
]
DEFAULT_SOURCES = [
    {"key": "ffzy", "name": "非凡", "api": "https://cj.ffzyapi.com/api.php/provide/vod/"},
    {"key": "lzi", "name": "量子", "api": "https://cj.lziapi.com/api.php/provide/vod/"},
    {"key": "bfzy", "name": "暴风", "api": "https://bfzyapi.com/api.php/provide/vod/"},
]

YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")
SPLIT = re.compile(r"[\s/|,，、;；·]+")
MAX_YEAR = 2028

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


def curl_text(url):
    out = subprocess.run(["curl", "-sL", "--compressed", "--max-time", "30", "-A", UA, url],
                         capture_output=True)
    return out.stdout.decode("utf-8", "replace")


def fetch(api, params):
    key = (api, tuple(sorted(params.items())))
    if key in CACHE:
        return CACHE[key]
    sep = "&" if "?" in api else "?"
    url = api + sep + urllib.parse.urlencode(params)
    last = None
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = json.loads(resp.read(3_000_000).decode("utf-8", "replace"))
            CACHE[key] = data
            time.sleep(0.06)
            return data
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 400:
                raise
            time.sleep(2.0 * (attempt + 1))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.8 * (attempt + 1))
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


class SourceCtx:
    def __init__(self, api):
        self.api = api
        self.cat_cache = {}

    def page(self, t, pg, extra=None):
        params = {"ac": "detail", "t": str(t), "pg": str(pg)}
        if extra:
            params.update(extra)
        return fetch(self.api, params)

    def fetch_all(self, t, pagecount, extra=None):
        def one(pg):
            d = self.page(t, pg, extra)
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

    def category_items(self, t, pagecount=None):
        if t in self.cat_cache:
            return self.cat_cache[t]
        first = self.page(t, 1, {"pagesize": "100"})
        pc = int(first.get("pagecount") or 0)
        if pc <= 0:
            self.cat_cache[t] = ([], 0)
            return self.cat_cache[t]
        if pagecount is not None:
            pc = pagecount
        items = self.fetch_all(t, pc, {"pagesize": "100"})
        self.cat_cache[t] = (items, pc)
        return self.cat_cache[t]


def verify_combo(ctx, classes, label, sel, tier, category="movie"):
    movie = next((c for c in classes if "电影" in str(c.get("type_name", ""))), None)
    tv = next((c for c in classes if any(k in str(c.get("type_name", "")) for k in ("连续剧", "电视剧", "国产剧"))), None)
    base_cat = movie if category == "movie" else tv
    if not base_cat:
        return ("skip", label, "no category class", 0, 0, 0, 0)
    genre_id = resolve_genre(classes, sel["client_type"]) if (category == "movie" and sel.get("client_type")) else None
    redirected = genre_id is not None
    effective_t = genre_id if redirected else str(base_cat["type_id"])

    plain_first = ctx.page(effective_t, 1, {"pagesize": "100"})
    plain_pc = int(plain_first.get("pagecount") or 0)
    if plain_pc <= 0:
        return ("skip", label, "empty category", 0, 0, 0, 0)
    limit = MAX_FULL_SCAN_PAGES if category == "movie" else MAX_TV_SCAN_PAGES
    if not redirected and plain_pc > limit:
        return ("skip", label, f"category too large ({plain_pc}p)", 0, 0, 0, 0)

    # 与 v339 一致：年份不再发源站（全分类本地严格过滤），只有地区可能被源站处理
    honored = {}
    cms_params = {}
    for dim, param in (("client_area", "area"),):
        want = sel.get(dim)
        if not want:
            continue
        pc = int((ctx.page(effective_t, 1, {"pagesize": "100", param: want}) or {}).get("pagecount") or 0)
        honored[dim] = 0 < pc < plain_pc
        if honored[dim]:
            cms_params[param] = want

    client_only = {}
    for dim in ("client_year", "client_area", "client_type"):
        want = sel.get(dim)
        if not want:
            continue
        if dim == "client_type" and redirected:
            continue
        if dim in honored and honored[dim]:
            continue
        client_only[dim] = want

    pc_with = plain_pc
    if cms_params:
        pc_with = int((ctx.page(effective_t, 1, {"pagesize": "100", **cms_params}) or {}).get("pagecount") or 0) or plain_pc

    if client_only:
        app_items = ctx.fetch_all(effective_t, pc_with, {"pagesize": "100", **cms_params})
        app_items = [v for v in app_items if all(match_dim(v, k, w) is not False for k, w in client_only.items())]
    else:
        app_items = ctx.fetch_all(effective_t, pc_with, {"pagesize": "100", **cms_params})

    truth_all, truth_pc = ctx.category_items(effective_t)
    truth = []
    for v in truth_all:
        ok = True
        for dim in ("client_year", "client_area", "client_type"):
            want = sel.get(dim)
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
    status = "ok" if not missing and not extra else "FAIL"
    detail = (f"{label}: t={effective_t} redir={int(redirected)} honored={honored} clientOnly={list(client_only)} "
              f"pc={pc_with}/{plain_pc} app={len(app_items)} truth={len(truth)} missing={len(missing)} extra={len(extra)}")
    if missing:
        detail += " MS:" + json.dumps([v.get("vod_name") for v in missing[:3]], ensure_ascii=False)
    if extra:
        detail += " EX:" + json.dumps([v.get("vod_name") for v in extra[:3]], ensure_ascii=False)
    if missing or extra:
        print("   " + detail, flush=True)
    return (status, label, detail, len(app_items), len(truth), len(missing), len(extra))


def collect_sources():
    sources, seen = [], set()

    def add(key, name, api):
        if not api or not api.startswith("http"):
            return
        norm = api.rstrip("/")
        if norm in seen:
            return
        seen.add(norm)
        sources.append({"key": (key or "cfg").strip(), "name": name, "api": api})

    live = json.loads((ROOT / "sources" / "live.json").read_text(encoding="utf-8"))
    for s in live:
        add(s["key"], s["name"], s["api"])
    for s in DEFAULT_SOURCES:
        add(s["key"], s["name"], s["api"])
    for url in CONFIG_URLS:
        text = curl_text(url)
        try:
            data = json.loads(text)
        except Exception:
            continue
        for s in data.get("sites") or []:
            if isinstance(s, dict) and s.get("type") in (0, 1) and s.get("api"):
                add(str(s.get("key", "")), str(s.get("name", "")), str(s.get("api")))
    return sources


COMBO_TIER1 = [
    ("2026+动作", {"client_year": "2026", "client_type": "动作"}),
    ("2025+动作", {"client_year": "2025", "client_type": "动作"}),
    ("更早+动作", {"client_year": "更早", "client_type": "动作"}),
    ("2026+大陆+动作", {"client_year": "2026", "client_area": "大陆", "client_type": "动作"}),
    ("2026+美国+动作", {"client_year": "2026", "client_area": "美国", "client_type": "动作"}),
    ("2026+香港+动作", {"client_year": "2026", "client_area": "香港", "client_type": "动作"}),
    ("2026+日本+动作", {"client_year": "2026", "client_area": "日本", "client_type": "动作"}),
    ("2026+喜剧", {"client_year": "2026", "client_type": "喜剧"}),
    ("2026+犯罪", {"client_year": "2026", "client_type": "犯罪"}),
    ("动作(无年份)", {"client_type": "动作"}),
]
COMBO_TIER2 = [
    ("2026(纯年份)", {"client_year": "2026"}),
    ("更早(纯年份)", {"client_year": "更早"}),
    ("2026+大陆(无类型)", {"client_year": "2026", "client_area": "大陆"}),
]


def main():
    sources = collect_sources()
    print(f"sources to test: {len(sources)} -> " + ", ".join(s["key"] for s in sources), flush=True)
    stats = {"ok": 0, "FAIL": 0, "skip": 0}
    failures = []
    for idx, src in enumerate(sources, 1):
        api = src["api"]
        print(f"\n[{idx}/{len(sources)}] == {src['name']} ({src['key']}) {api}", flush=True)
        try:
            classes = (fetch(api, {"ac": "list"}) or {}).get("class") or []
        except Exception as exc:  # noqa: BLE001
            print(f"   unreachable: {type(exc).__name__}: {exc}", flush=True)
            stats["skip"] += 1
            continue
        if not classes:
            print("   no classes", flush=True)
            stats["skip"] += 1
            continue
        ctx = SourceCtx(api)
        print(f"   classes={len(classes)}", flush=True)
        for label, sel in COMBO_TIER1:
            try:
                result = verify_combo(ctx, classes, label, sel, 1)
            except Exception as exc:  # noqa: BLE001
                result = ("FAIL", label, f"error {type(exc).__name__}: {exc}", 0, 0, 0, 0)
            stats[result[0]] += 1
            print(f"   [{result[0]:4}] {result[2]}", flush=True)
            if result[0] == "FAIL":
                failures.append(f"{src['key']} {result[2]}")
        for label, sel in COMBO_TIER2:
            try:
                result = verify_combo(ctx, classes, label, sel, 2)
            except Exception as exc:  # noqa: BLE001
                result = ("FAIL", label, f"error {type(exc).__name__}: {exc}", 0, 0, 0, 0)
            stats[result[0]] += 1
            print(f"   [{result[0]:4}] {result[2]}", flush=True)
            if result[0] == "FAIL":
                failures.append(f"{src['key']} {result[2]}")
        for label, sel in (
                ("剧集 2026+动作", {"client_year": "2026", "client_type": "动作"}),
                ("剧集 2026+爱情", {"client_year": "2026", "client_type": "爱情"}),
        ):
            try:
                result = verify_combo(ctx, classes, label, sel, 3, category="tv")
            except Exception as exc:  # noqa: BLE001
                result = ("FAIL", label, f"error {type(exc).__name__}: {exc}", 0, 0, 0, 0)
            stats[result[0]] += 1
            print(f"   [{result[0]:4}] {result[2]}", flush=True)
            if result[0] == "FAIL":
                failures.append(f"{src['key']} {result[2]}")
        ctx.cat_cache.clear()
    print("\n==== SUMMARY ====", flush=True)
    print(f"ok={stats['ok']} fail={stats['FAIL']} skip={stats['skip']}", flush=True)
    if failures:
        print("FAILURES:", flush=True)
        for f in failures:
            print("  -", f, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
