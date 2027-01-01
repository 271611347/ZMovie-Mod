#!/usr/bin/env python3
"""Fetch every built-in config URL and inventory its CMS sites."""
import json
import subprocess
from pathlib import Path

CONFIGS = [
    "https://ysc.tengxuntaobao.win/",
    "https://tv.xn--yhqu5zs87a.top",
    "http://xn--z7x900a.net/tv",
    "https://9280.kstore.vip/newwex.json",
    "http://肥猫.net/",
    "http://xhztv.top/xhz",
    "https://9877.kstore.space/sun.json",
]
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"


def curl_text(url):
    out = subprocess.run(
        ["curl", "-sL", "--compressed", "--max-time", "30", "-A", UA, url],
        capture_output=True,
    )
    return out.stdout.decode("utf-8", "replace")


def main():
    total = {}
    for url in CONFIGS:
        text = curl_text(url)
        if not text:
            print(f"== {url}: EMPTY", flush=True)
            continue
        try:
            data = json.loads(text)
        except Exception:
            import re
            links = re.findall(r'https?://[^"\'<>\s]+', text)
            links = [l for l in links if l.endswith(".json") or "config" in l.lower() or "api" in l.lower() or "tvbox" in l.lower()]
            print(f"== {url}: not JSON len={len(text)} head={text[:160]!r}", flush=True)
            print("   links:", links[:20], flush=True)
            continue
        sites = data.get("sites") or []
        kinds = {}
        cms = []
        for s in sites:
            if not isinstance(s, dict):
                continue
            t = s.get("type", 0)
            kinds[t] = kinds.get(t, 0) + 1
            if t in (0, 1) and s.get("api"):
                cms.append((str(s.get("key", "")), str(s.get("name", "")), str(s.get("api", ""))))
        print(f"== {url}: sites={len(sites)} kinds={kinds} cms={len(cms)}", flush=True)
        for key, name, api in cms:
            total[api.rstrip("/")] = (key, name, api)
            print(f"   {key:<14} {name:<18} {api}", flush=True)
    print(f"\n== distinct CMS apis across all configs: {len(total)}", flush=True)
    Path("config_cms_sites.json").write_text(
        json.dumps([{"key": k, "name": n, "api": a} for k, n, a in total.values()], ensure_ascii=False, indent=1),
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
