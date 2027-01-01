#!/usr/bin/env python3
"""Simulate the Java ClientFilter + SourceViewModel filter pipeline against live CMS APIs."""
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
CACHE = {}

AREA_ALIASES = [
    ["大陆", "大陆", "中国大陆", "中国", "内地", "国产", "国语", "普通话", "汉语", "中文", "华语"],
    ["香港", "香港", "港", "粤语", "广东话"],
    ["台湾", "台湾", "台", "闽南语", "台语"],
    ["美国", "美国", "美", "英语", "英文"],
    ["韩国", "韩国", "韩", "韩语", "韩文"],
    ["日本", "日本", "日", "日语", "日文"],
    ["泰国", "泰国", "泰", "泰语"],
    ["英国", "英国", "英", "英剧"],
    ["法国", "法国", "法", "法语"],
    ["德国", "德国", "德", "德语"],
    ["印度", "印度", "印", "印地语"],
    ["俄罗斯", "俄罗斯", "俄", "俄语"],
    ["加拿大", "加拿大", "加"],
    ["澳大利亚", "澳大利亚", "澳洲", "澳"],
]
TYPE_ALIASES = [
    ["动作", "动作", "武打", "功夫", "武侠"],
    ["喜剧", "喜剧", "搞笑", "幽默"],
    ["爱情", "爱情", "言情", "恋爱"],
    ["科幻", "科幻", "未来"],
    ["恐怖", "恐怖", "惊悚", "鬼片", "灵异"],
    ["剧情", "剧情", "文艺", "家庭"],
    ["动画", "动画", "动漫", "番剧", "国漫", "日漫"],
    ["悬疑", "悬疑", "推理", "悬念"],
    ["犯罪", "犯罪", "罪案", "警匪"],
    ["战争", "战争", "军事", "历史"],
    ["奇幻", "奇幻", "魔幻", "玄幻"],
    ["冒险", "冒险", "探险"],
    ["武侠", "武侠", "功夫", "古装武侠"],
    ["古装", "古装", "古代", "宫廷"],
    ["纪录片", "纪录片", "纪录", "纪实"],
    ["综艺", "综艺", "真人秀", "脱口秀", "晚会"],
    ["短剧", "短剧", "微短剧", "爽剧"],
    ["音乐", "音乐", "歌舞", "唱作"],
]
CATEGORY_ONLY = set("""
电影 电视剧 连续剧 剧集 剧场 综艺 娱乐 真人秀 动漫 动画 番剧 纪录片 记录片 纪录 纪实
国产剧 内地剧 大陆剧 香港剧 港剧 台湾剧 台剧 日本剧 日剧 韩国剧 韩剧 欧美剧 海外剧 泰国剧
国产动漫 大陆动漫 日韩动漫 欧美动漫 港台动漫 日本动漫 大陆综艺 港台综艺 日韩综艺 欧美综艺 海外综艺
电影解说 影视解说
""".split())
SPLIT = re.compile(r"[\s/|,，、;；·]+")
YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")
MAX_YEAR = 2028


def fetch(api, params):
    key = (api, tuple(sorted(params.items())))
    if key in CACHE:
        return CACHE[key]
    sep = "&" if "?" in api else "?"
    url = api + sep + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
    with urllib.request.urlopen(req, timeout=18) as resp:
        data = json.loads(resp.read(3_000_000).decode("utf-8", "replace"))
    CACHE[key] = data
    return data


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
            return None
        if want == "更早":
            return y < 2010
        try:
            return y == int(want)
        except ValueError:
            return None
    if key == "client_area":
        cands = [t for t in tokens(v.get("vod_area")) if t not in ("#", "-", "0", "null", "未知", "其他")]
        if not cands:
            cands = []
            for src in tokens(v.get("type_name")) + tokens(v.get("vod_lang")):
                for g in AREA_ALIASES:
                    if any(a in src for a in g[1:]):
                        if g[0] not in cands:
                            cands.append(g[0])
                        break
        if not cands:
            return None
        for alias in aliases_for(AREA_ALIASES, want):
            for c in cands:
                if alias in c:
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
                if alias in t:
                    return True
        return False
    return None


def match_dim_set(v, client_only):
    return all(match_dim(v, k, want) is not False for k, want in client_only.items())


def client_only_dims(selection, probe):
    out = {}
    for key in ("client_year", "client_area", "client_type"):
        want = selection.get(key)
        if not want:
            continue
        honored = any(match_dim(v, key, want) is True for v in probe)
        if not honored:
            out[key] = want
    return out


def simulate(api, class_id, selection, label):
    params = {"ac": "detail", "t": str(class_id), "pg": "1", "pagesize": "100"}
    cms = {"year": selection.get("client_year"), "area": selection.get("client_area"), "class": selection.get("client_type")}
    cms = {k: v for k, v in cms.items() if v}
    req = dict(params, **cms)
    first = fetch(api, req)
    items = first.get("list") or []
    client_only = client_only_dims(selection, items)
    print(f"  [{label}] first pagecount={first.get('pagecount')} total={first.get('total')} "
          f"items={len(items)} clientOnly={client_only}", flush=True)
    if not client_only and cms:
        hits = [v for v in items if match_dim_set(v, client_only)]
        print(f"    server-honored path: visible hits={len(hits)}/"
              f"{len(items)} sample={[v.get('vod_name') for v in hits[:5]]}", flush=True)
        return
    max_page = min(max(1, int(first.get("pagecount") or 1)), 80)
    all_items = list(items)
    with ThreadPoolExecutor(max_workers=10) as pool:
        pages = list(pool.map(lambda p: fetch(api, dict(params, pg=str(p), **cms)), range(2, max_page + 1)))
    for page in pages:
        all_items.extend(page.get("list") or [])
    hits = [v for v in all_items if match_dim_set(v, client_only)]
    print(f"    scan path: pages={max_page} scanned={len(all_items)} hits={len(hits)} "
          f"sample={[(v.get('vod_name'), v.get('vod_year'), v.get('type_name'), v.get('vod_class')) for v in hits[:5]]}", flush=True)


def main():
    live = json.loads((ROOT / "sources" / "live.json").read_text(encoding="utf-8"))[:5]
    live += [
        {"key": "ffzy", "name": "非凡", "api": "https://cj.ffzyapi.com/api.php/provide/vod/"},
        {"key": "lzi", "name": "量子", "api": "https://cj.lziapi.com/api.php/provide/vod/"},
    ]
    selection = {"client_year": "2026", "client_type": "动作"}
    for src in live:
        api = src["api"]
        classes = (fetch(api, {"ac": "list"}) or {}).get("class") or []
        movie = next((c for c in classes if "电影" in str(c.get("type_name", ""))), None)
        action = next((c for c in classes if str(c.get("type_name", "")) in ("动作片", "动作")), None)
        print(f"\n=== {src['name']} movie={movie and (movie['type_id'], movie['type_name'])} "
              f"action={action and (action['type_id'], action['type_name'])}", flush=True)
        if not movie:
            continue
        try:
            simulate(api, movie["type_id"], selection, "2026+动作 (current)")
            if action:
                # 用源站的动作片分类 id 替代 t，只保留年份条件
                simulate(api, action["type_id"], {"client_year": "2026"}, "t=动作片 + 2026")
        except Exception as exc:  # noqa: BLE001
            print("  ERROR", type(exc).__name__, exc, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
