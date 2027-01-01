#!/usr/bin/env python3
"""Apply the Z影视 mod on top of a clean upstream source tree.

The mod keeps two features in every synced build:
1. Phone/tablet QR web page can push live-source URLs to the TV.
2. In-app updates read releases from the fork's own GitHub repository.

The script is run by GitHub Actions against a freshly downloaded upstream tag.
Failures are intentional: if upstream changes a file we patch, the workflow
stops instead of silently shipping a build without the mod.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
REPO_ROOT = MOD_DIR.parent
CONFIG = json.loads((MOD_DIR / "config.json").read_text(encoding="utf-8"))
OWNER, REPO = CONFIG["repo"].split("/", 1)
REPO_URL = f"https://github.com/{OWNER}/{REPO}"
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}"

# 内置采集源兜底：sources/live.json 不存在（探活任务还没跑过）时用这一份。
DEFAULT_EXTRA_SITES = [
    ("ffzy", "非凡┃影视", "https://cj.ffzyapi.com/api.php/provide/vod/"),
    ("lzi", "量子┃影视", "https://cj.lziapi.com/api.php/provide/vod/"),
    ("bfzy", "暴风┃影视", "https://bfzyapi.com/api.php/provide/vod/"),
    ("jszy", "极速┃影视", "https://jszyapi.com/api.php/provide/vod/"),
]
SOURCES_LIVE = REPO_ROOT / "sources" / "live.json"
MAX_EXTRA_SITES = 16


def die(message: str) -> None:
    print(f"apply_mod: {message}", file=sys.stderr)
    sys.exit(1)


def read(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        die(f"missing file: {rel}")
    return path.read_text(encoding="utf-8")


def write(root: Path, rel: str, text: str) -> None:
    (root / rel).write_text(text, encoding="utf-8")
    print(f"patched {rel}")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        die(f"{label}: expected one anchor, found {count}")
    return text.replace(old, new, 1)


def replace_method_between(text: str, start_marker: str, end_marker: str,
                           replacement: str, label: str) -> str:
    start = text.find(start_marker)
    end = text.find(end_marker, start + len(start_marker)) if start >= 0 else -1
    if start < 0 or end < 0 or end <= start:
        die(f"{label}: method anchors missing")
    return text[:start] + replacement + text[end:]


def snippet(name: str) -> str:
    return (MOD_DIR / "files" / "snippets" / name).read_text(encoding="utf-8")


def java_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def load_extra_sites() -> list:
    """读取 sources/live.json（探活脚本写入的可用采集源），缺失则回退到默认 4 个。"""
    if not SOURCES_LIVE.is_file():
        print("sources/live.json missing, using default EXTRA_SITES")
        return list(DEFAULT_EXTRA_SITES)
    try:
        raw = json.loads(SOURCES_LIVE.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"sources/live.json unreadable ({exc}), using default EXTRA_SITES")
        return list(DEFAULT_EXTRA_SITES)
    entries = []
    seen_api = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", "")).strip()
        name = str(item.get("name", "")).strip()
        api = str(item.get("api", "")).strip()
        if not key or not name or not api.startswith("http"):
            continue
        norm = api.rstrip("/")
        if norm in seen_api:
            continue
        seen_api.add(norm)
        entries.append((key, name, api))
        if len(entries) >= MAX_EXTRA_SITES:
            break
    if not entries:
        print("sources/live.json empty, using default EXTRA_SITES")
        return list(DEFAULT_EXTRA_SITES)
    # 原默认 4 个采集源即便这次探活慢一点也保留（探活只按延迟取前 10）
    for key, name, api in DEFAULT_EXTRA_SITES:
        if len(entries) >= MAX_EXTRA_SITES:
            break
        if api.rstrip("/") in seen_api:
            continue
        seen_api.add(api.rstrip("/"))
        entries.append((key, name, api))
    print(f"EXTRA_SITES from live.json: {len(entries)}")
    return entries


def patch_extra_sites(root: Path) -> None:
    """把探活通过的采集源写进 DefaultConfig.EXTRA_SITES，随安装包一起带上。"""
    rel = "app/src/main/java/com/github/tvbox/osc/util/DefaultConfig.java"
    text = read(root, rel)
    start = text.find("public static final String[][] EXTRA_SITES = {")
    end = text.find("};", start) if start >= 0 else -1
    if start < 0 or end < 0:
        die("DefaultConfig: EXTRA_SITES block not found")
    entries = load_extra_sites()
    lines = ["public static final String[][] EXTRA_SITES = {"]
    for key, name, api in entries:
        lines.append(
            f'            {{"{java_string(key)}", "{java_string(name)}", "{java_string(api)}"}},'
        )
    lines.append("    };")
    text = text[:start] + "\n".join(lines) + text[end + 2:]
    write(root, rel, text)


def patch_video_tags(root: Path) -> None:
    """Movie.Video 增加 tags 字段并让 JSON 解析把 vod_class 一并存进去。

    源站的 type_name 只是分类名（国产剧/大陆综艺/国产动漫……），题材信息在 vod_class 里。
    本地筛选要按“动作/科幻/悬疑”这类题材过滤，就必须保留 vod_class。
    """
    movie_rel = "app/src/main/java/com/github/tvbox/osc/bean/Movie.java"
    movie = read(root, movie_rel)
    if "public String tags;" not in movie:
        movie = replace_once(
            movie,
            "        @XStreamAlias(\"type\")//类型名称\n        public String type;\n",
            "        @XStreamAlias(\"type\")//类型名称\n        public String type;\n"
            "        /** 源站 vod_class（题材串，如 \"剧情,爱情,古装\"），供本地筛选使用 */\n"
            "        public String tags;\n",
            "Movie.Video tags field",
        )
        write(root, movie_rel, movie)

    json_rel = "app/src/main/java/com/github/tvbox/osc/bean/AbsJson.java"
    aj = read(root, json_rel)
    if "video.tags = vod_class;" not in aj:
        aj = replace_once(
            aj,
            "            video.type = NullUtil.isNull(type_name) ? vod_class : type_name;\n",
            "            video.type = NullUtil.isNull(type_name) ? vod_class : type_name;\n"
            "            video.tags = vod_class;\n",
            "AbsJsonVod tags",
        )
        write(root, json_rel, aj)


def patch_update_client(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/util/UpdateClient.java"
    text = read(root, rel)
    text, n = re.subn(
        r'(public static final String GITEE_REPOSITORY = ")[^"]*(";)',
        rf"\g<1>{REPO_URL}\g<2>",
        text,
        count=1,
    )
    if n != 1:
        die("UpdateClient: GITEE_REPOSITORY anchor missing")
    text, n = re.subn(
        r'(public static final String GITEE_LATEST_RELEASE_URL = ")[^"]*(";)',
        rf"\g<1>{API_URL}/releases/latest\g<2>",
        text,
        count=1,
    )
    if n != 1:
        die("UpdateClient: GITEE_LATEST_RELEASE_URL anchor missing")
    text, n = re.subn(
        r'(public static final String GITHUB_REPOSITORY = ")[^"]*(";)',
        rf"\g<1>{REPO_URL}\g<2>",
        text,
        count=1,
    )
    if n != 1:
        die("UpdateClient: GITHUB_REPOSITORY anchor missing")
    write(root, rel, text)


def patch_refresh_event(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/event/RefreshEvent.java"
    text = read(root, rel)
    if "TYPE_LIVE_SOURCE_PUSH" not in text:
        text = replace_once(
            text,
            "    public static final int TYPE_HOME_SETTINGS_CHANGED = 12;\n",
            "    public static final int TYPE_HOME_SETTINGS_CHANGED = 12;\n"
            "    public static final int TYPE_LIVE_SOURCE_PUSH = 13;\n",
            "RefreshEvent constant",
        )
    write(root, rel, text)


def patch_data_receiver(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/server/DataReceiver.java"
    text = read(root, rel)
    if "onLiveReceived" not in text:
        text = replace_once(
            text,
            "    void onPushReceived(String url);\n",
            "    void onPushReceived(String url);\n\n"
            "    /** Receive a live source pushed from the phone web page. */\n"
            "    void onLiveReceived(String name, String content);\n",
            "DataReceiver method",
        )
    write(root, rel, text)


def patch_control_manager(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/server/ControlManager.java"
    text = read(root, rel)
    if "onLiveReceived" not in text:
        anchor = (
            "                @Override\n"
            "                public void onPushReceived(String url) {\n"
            "                    EventBus.getDefault().post(new RefreshEvent(RefreshEvent.TYPE_PUSH_URL, url));\n"
            "                }\n"
        )
        addition = (
            anchor
            + "\n"
            "                @Override\n"
            "                public void onLiveReceived(String name, String content) {\n"
            "                    int added = com.github.tvbox.osc.util.LiveSourceManager.addPushedSources(name, content);\n"
            "                    if (added > 0) {\n"
            "                        EventBus.getDefault().post(new RefreshEvent(RefreshEvent.TYPE_LIVE_SOURCE_PUSH, added));\n"
            "                    }\n"
            "                }\n"
        )
        text = replace_once(text, anchor, addition, "ControlManager receiver")
    write(root, rel, text)


def patch_input_request(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/server/InputRequestProcess.java"
    text = read(root, rel)
    if '"/action".equals(fileName) && "live".equals(params.get("do"))' not in text:
        method = (
            "    public NanoHTTPD.Response doResponse(NanoHTTPD.IHTTPSession session, String fileName, "
            "Map<String, String> params, Map<String, String> files) {\n"
        )
        block = (
            '        if ("/action".equals(fileName) && "live".equals(params.get("do"))) {\n'
            "            DataReceiver receiver = remoteServer.getDataReceiver();\n"
            '            String url = params.get("url");\n'
            "            if (receiver == null || url == null || url.trim().isEmpty()) {\n"
            "                return NanoHTTPD.newFixedLengthResponse(NanoHTTPD.Response.Status.BAD_REQUEST,\n"
            '                        "text/html; charset=utf-8",\n'
            "                        \"<!doctype html><html><head><meta charset='utf-8'><title>未填写直播源</title></head>\"\n"
            '                        + "<body style=\'font-family:sans-serif;padding:32px\'><h2>没有填写直播源地址</h2>"\n'
            "                        + \"<p>请返回上一页并粘贴 M3U 或 TXT 地址。</p></body></html>\");\n"
            "            }\n"
            '            String name = params.get("name");\n'
            '            receiver.onLiveReceived(name == null ? "" : name.trim(), url.trim());\n'
            "            return NanoHTTPD.newFixedLengthResponse(NanoHTTPD.Response.Status.OK,\n"
            '                    "text/html; charset=utf-8",\n'
            "                    \"<!doctype html><html><head><meta charset='utf-8'><title>已推送</title></head>\"\n"
            '                    + "<body style=\'font-family:sans-serif;padding:32px\'><h2>已发送到电视</h2>"\n'
            "                    + \"<p>请回到电视上的「直播源管理」查看。重复地址会自动跳过。</p></body></html>\");\n"
            "        }\n"
        )
        text = replace_once(text, method, method + block, "InputRequestProcess method")
    write(root, rel, text)


def patch_remote_server(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/server/RemoteServer.java"
    text = read(root, rel)
    if '"/live"' not in text:
        lines = text.splitlines(keepends=True)
        index = next((i for i, line in enumerate(lines) if '"/favicon.ico"' in line), -1)
        if index < 0:
            die("RemoteServer: /favicon.ico route not found")
        addition = (
            '        getRequestList.add(new RawRequestProcess(this.mContext, "/live", '
            "R.raw.live_push, NanoHTTPD.MIME_HTML));\n"
            '        getRequestList.add(new RawRequestProcess(this.mContext, "/live.html", '
            "R.raw.live_push, NanoHTTPD.MIME_HTML));\n"
        )
        lines.insert(index + 1, addition)
        text = "".join(lines)
    write(root, rel, text)


def patch_live_source_manager(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/util/LiveSourceManager.java"
    text = read(root, rel)
    if "addPushedSources" not in text:
        anchor = "    public static List<Source> builtIns() {\n"
        method = (
            "    /** Add URLs (one per line) or one complete M3U passed from the remote web page. */\n"
            "    public static int addPushedSources(String name, String content) {\n"
            "        if (content == null) return 0;\n"
            "        String value = content.trim();\n"
            "        if (value.isEmpty()) return 0;\n"
            "        ArrayList<Source> sources = new ArrayList<>(getSources());\n"
            "        Set<String> seen = new HashSet<>();\n"
            "        for (Source source : sources) seen.add(key(source.content));\n"
            "        ArrayList<String> entries = new ArrayList<>();\n"
            '        if (value.contains("#EXTM3U") || value.contains("#EXTINF")) {\n'
            "            entries.add(value);\n"
            "        } else {\n"
            '            for (String line : value.split("\\\\r?\\\\n")) {\n'
            "                String one = line.trim();\n"
            "                if (!one.isEmpty()) entries.add(one);\n"
            "            }\n"
            "        }\n"
            '        String baseName = name == null ? "" : name.trim();\n'
            "        int added = 0;\n"
            "        for (String entry : entries) {\n"
            "            if (!seen.add(key(entry))) continue;\n"
            "            String sourceName;\n"
            "            if (baseName.isEmpty()) {\n"
            "                sourceName = defaultName(entry, entries.size() > 1\n"
            '                        ? "手机推送 " + (added + 1) : "手机推送");\n'
            "            } else {\n"
            '                sourceName = entries.size() > 1 ? baseName + " " + (added + 1) : baseName;\n'
            "            }\n"
            "            sources.add(create(sourceName, entry, true));\n"
            "            added++;\n"
            "        }\n"
            "        if (added > 0) saveUserSources(sources);\n"
            "        return added;\n"
            "    }\n\n"
        )
        text = replace_once(text, anchor, method + anchor, "LiveSourceManager method")
    write(root, rel, text)


def patch_live_activity(root: Path) -> None:
    rel = "app/src/main/java/com/github/tvbox/osc/ui/activity/LiveSourceManagerActivity.java"
    text = read(root, rel)

    if "private TextView toggle, edit, sort, delete, hint;" in text and "scan;" not in text:
        text = replace_once(
            text,
            "    private TextView toggle, edit, sort, delete, hint;\n",
            "    private TextView toggle, edit, sort, delete, hint, scan;\n",
            "LiveSourceManagerActivity field",
        )

    if "scan = findViewById(R.id.liveSourceScan);" not in text:
        anchor = "        hint = findViewById(R.id.liveSourceHint);\n"
        addition = (
            anchor
            + "        scan = findViewById(R.id.liveSourceScan);\n"
            + "        scan.setOnClickListener(v -> showLivePushQr());\n"
            + "        if (!org.greenrobot.eventbus.EventBus.getDefault().isRegistered(this)) {\n"
            + "            org.greenrobot.eventbus.EventBus.getDefault().register(this);\n"
            + "        }\n"
        )
        text = replace_once(text, anchor, addition, "LiveSourceManagerActivity init")

    text = replace_once(
        text,
        "            row.setNextFocusRightId(R.id.liveSourceToggle);\n",
        "            row.setNextFocusRightId(R.id.liveSourceScan);\n",
        "LiveSourceManagerActivity row focus",
    )

    if "TextView[] buttons = {toggle, edit, sort, delete};" in text:
        text = replace_once(
            text,
            "        TextView[] buttons = {toggle, edit, sort, delete};\n",
            "        TextView[] buttons = {scan, toggle, edit, sort, delete};\n",
            "LiveSourceManagerActivity buttons",
        )
        text = replace_once(
            text,
            "        toggle.setText(moving ? \"上移\" : selected != null && selected.enabled ? \"停用此源\" : \"启用此源\");\n",
            "        scan.setEnabled(!moving);\n"
            "        toggle.setText(moving ? \"上移\" : selected != null && selected.enabled ? \"停用此源\" : \"启用此源\");\n",
            "LiveSourceManagerActivity scan state",
        )

    if "new TextView[]{scan, toggle, edit, sort, delete}" not in text:
        text = replace_once(
            text,
            "        for (TextView button : new TextView[]{toggle, edit, sort, delete}) {\n",
            "        for (TextView button : new TextView[]{scan, toggle, edit, sort, delete}) {\n",
            "LiveSourceManagerActivity focusActions",
        )

    if "private void showLivePushQr()" not in text:
        anchor = "    private int mm(int value) {\n"
        methods = (
            "    private void showLivePushQr() {\n"
            "        com.github.tvbox.osc.server.ControlManager.get().startServer(getApplicationContext());\n"
            "        String base = com.github.tvbox.osc.server.ControlManager.get().getAddress(false);\n"
            "        if (TextUtils.isEmpty(base)) {\n"
            "            android.widget.Toast.makeText(this, \"请确认电视已连接局域网后再试\", android.widget.Toast.LENGTH_SHORT).show();\n"
            "            return;\n"
            "        }\n"
            '        String url = base.endsWith("/") ? base + "live" : base + "/live";\n'
            "        BaseDialog dialog = new BaseDialog(this);\n"
            "        dialog.setContentView(R.layout.dialog_live_push);\n"
            "        android.widget.ImageView qr = dialog.findViewById(R.id.ivLivePushQr);\n"
            "        TextView address = dialog.findViewById(R.id.tvLivePushAddress);\n"
            "        address.setText(url);\n"
            "        int size = me.jessyan.autosize.utils.AutoSizeUtils.mm2px(this, 240);\n"
            "        qr.setImageBitmap(com.github.tvbox.osc.ui.tv.QRCodeGen.generateBitmap(url, size, size));\n"
            "        dialog.findViewById(R.id.btnLivePushClose).setOnClickListener(v -> dialog.dismiss());\n"
            "        dialog.show();\n"
            "    }\n\n"
            "    @org.greenrobot.eventbus.Subscribe(threadMode = org.greenrobot.eventbus.ThreadMode.MAIN)\n"
            "    public void onLiveSourcePushed(com.github.tvbox.osc.event.RefreshEvent event) {\n"
            "        if (event == null || event.type != com.github.tvbox.osc.event.RefreshEvent.TYPE_LIVE_SOURCE_PUSH) return;\n"
            "        if (originalOrder != null) return;\n"
            "        sources = new ArrayList<>(LiveSourceManager.getSources());\n"
            "        if (sources.isEmpty()) {\n"
            "            selected = null;\n"
            "        } else if (event.obj instanceof Integer && ((Integer) event.obj) > 0) {\n"
            "            selected = sources.get(sources.size() - 1);\n"
            "        } else if (selected == null || !sources.contains(selected)) {\n"
            "            int index = Math.max(0, Math.min(Hawk.get(LAST_SELECTED, 0), sources.size() - 1));\n"
            "            selected = sources.get(index);\n"
            "        }\n"
            "        renderRows();\n"
            "        updatePanel();\n"
            "        focusSelected();\n"
            "    }\n\n"
            "    @Override\n"
            "    protected void onDestroy() {\n"
            "        if (org.greenrobot.eventbus.EventBus.getDefault().isRegistered(this)) {\n"
            "            org.greenrobot.eventbus.EventBus.getDefault().unregister(this);\n"
            "        }\n"
            "        super.onDestroy();\n"
            "    }\n\n"
        )
        text = replace_once(text, anchor, methods + anchor, "LiveSourceManagerActivity methods")
    write(root, rel, text)


def patch_activity_layout(root: Path) -> None:
    rel = "app/src/main/res/layout/activity_live_source_manager.xml"
    text = read(root, rel)
    if "@+id/liveSourceScan" not in text:
        anchor = '                <TextView\n                    android:id="@+id/liveSourceToggle"\n'
        block = (
            '                <TextView\n'
            '                    android:id="@+id/liveSourceScan"\n'
            '                    android:layout_width="match_parent"\n'
            '                    android:layout_height="54mm"\n'
            '                    android:layout_marginBottom="10mm"\n'
            '                    android:background="@drawable/selector_settings_action"\n'
            '                    android:clickable="true"\n'
            '                    android:focusable="true"\n'
            '                    android:gravity="center_vertical"\n'
            '                    android:paddingLeft="18mm"\n'
            '                    android:paddingRight="18mm"\n'
            '                    android:text="手机扫码推送直播源"\n'
            '                    android:textColor="@color/color_FFFFFF"\n'
            '                    android:textSize="17mm" />\n\n'
        )
        text = replace_once(text, anchor, block + anchor, "activity_live_source_manager layout")
    write(root, rel, text)


def patch_source_categories_and_nav(root: Path) -> None:
    """Restore source-specific categories/filters and keep navigation visible.

    Upstream 1.7.33 replaced every source's category list with five fixed
    official categories. Their filters only partially map to the fallback
    feeds, which makes filtering appear broken for all collect sources. The
    old source-driven category pipeline is restored here.
    """
    home_rel = "app/src/main/java/com/github/tvbox/osc/ui/activity/HomeActivity.java"
    text = read(root, home_rel)

    if "OfficialCategoryFeed.buildOfficialCategories" in text:
        text = replace_once(
            text,
            "        List<MovieSort.SortData> sortDataList = OfficialCategoryFeed.buildOfficialCategories(true);\n",
            "        List<MovieSort.SortData> sortDataList = DefaultConfig.adjustSort(\"\", new ArrayList<>(), true);\n",
            "HomeActivity initial source categories",
        )
        text = replace_once(
            text,
            "            applyCategoryList(OfficialCategoryFeed.buildOfficialCategories(true), absXml);\n",
            "            applyCategoryList(mapped, absXml);\n",
            "HomeActivity live source categories",
        )
        text = replace_once(
            text,
            "            applyCategoryList(OfficialCategoryFeed.buildOfficialCategories(true), cachedHome);\n",
            "            applyCategoryList(DefaultConfig.adjustSort(source.getKey(), readCachedCategories(source), true), cachedHome);\n",
            "HomeActivity cached source categories",
        )

    if "OfficialCategoryFeed.buildOfficialCategories" in text:
        die("HomeActivity still uses fixed official categories")
    if "applyCategoryList(mapped, absXml);" not in text:
        die("HomeActivity source category application not found")

    # The immersive layout fades the top navigation away after 3.5s. Treat it
    # as the permanently-visible Apple TV top bar so navigation never hides,
    # including when an older install stored style 3.
    old_layout = "    public void applyLayoutStyle(int mode) {\n        this.mCurrentLayoutStyle = mode;\n"
    if "if (mode == HawkConfig.HOME_LAYOUT_IMMERSIVE)" not in text:
        text = replace_once(
            text,
            old_layout,
            "    public void applyLayoutStyle(int mode) {\n"
            "        if (mode == HawkConfig.HOME_LAYOUT_IMMERSIVE) {\n"
            "            mode = HawkConfig.HOME_LAYOUT_APPLE_TV;\n"
            "            try { Hawk.put(HawkConfig.HOME_LAYOUT_STYLE, mode); } catch (Throwable ignored) {}\n"
            "        }\n"
            "        this.mCurrentLayoutStyle = mode;\n",
            "HomeActivity invisible navigation",
        )
    write(root, home_rel, text)

    hawk_rel = "app/src/main/java/com/github/tvbox/osc/util/HawkConfig.java"
    hawk = read(root, hawk_rel)
    hawk = replace_once(
        hawk,
        "    public static final int HOME_LAYOUT_DEFAULT = HOME_LAYOUT_IMMERSIVE; // 默认使用极简全屏画报沉浸\n",
        "    public static final int HOME_LAYOUT_DEFAULT = HOME_LAYOUT_APPLE_TV; // 默认使用常驻顶部导航\n",
        "HawkConfig default layout",
    )
    write(root, hawk_rel, hawk)


def bump_mod_version_code(root: Path) -> None:
    """Keep our build code ahead of the same upstream version for hotfixes."""
    rel = "app/build.gradle"
    text = read(root, rel)
    match = re.search(r"versionCode\s+(\d+)", text)
    if not match:
        die("build.gradle versionCode not found")
    upstream_code = int(match.group(1))
    offset = int(CONFIG.get("version_code_offset", 0))
    if offset <= 0:
        die("version_code_offset must be positive")
    new_code = upstream_code + offset
    if new_code <= upstream_code:
        die("invalid mod versionCode")
    text = re.sub(r"(versionCode\s+)\d+", rf"\g<1>{new_code}", text, count=1)
    write(root, rel, text)
    print(f"versionCode: {upstream_code} -> {new_code}")


def patch_client_side_filter(root: Path) -> None:
    """Port the old modified APK's 影视仓-style filter (ClientFilter).

    The upstream application only exposes filters supplied by the source's own
    category metadata and its filter button is never shown. The old build added
    generic Year/Area/Type conditions to every category, made the filter button
    visible, and fetched/scan all pages before filtering locally. Port all of
    that behaviour here so every source can be filtered on phone and TV.
    """
    util = MOD_DIR / "files" / "ClientFilter.java"
    target = root / "app/src/main/java/com/github/tvbox/osc/util/ClientFilter.java"
    patch_video_tags(root)
    shutil.copyfile(util, target)
    print("added ClientFilter.java")

    grid_rel = "app/src/main/java/com/github/tvbox/osc/ui/fragment/GridFragment.java"
    grid = read(root, grid_rel)
    if "import com.github.tvbox.osc.util.ClientFilter;" not in grid:
        grid = replace_once(
            grid,
            "import com.github.tvbox.osc.ui.tv.widget.LoadMoreView;\n",
            "import com.github.tvbox.osc.ui.tv.widget.LoadMoreView;\n"
            "import com.github.tvbox.osc.util.ClientFilter;\n",
            "GridFragment ClientFilter import",
        )
    if "import java.util.HashSet;" not in grid:
        grid = replace_once(
            grid,
            "import java.util.ArrayList;\n",
            "import java.util.ArrayList;\nimport java.util.HashSet;\n",
            "GridFragment HashSet import",
        )
    if "private int autoFilterPages;" not in grid:
        grid = replace_once(
            grid,
            "    private int lastFocusedPosition;\n",
            "    private int lastFocusedPosition;\n    private int autoFilterPages;\n",
            "GridFragment autoFilterPages field",
        )

    grid = replace_method_between(
        grid,
        "    public GridFragment setArguments(MovieSort.SortData sortData) {",
        "    public String getCategoryIdentity() {",
        snippet("grid_setArguments.java"),
        "GridFragment.setArguments",
    )
    grid = replace_method_between(
        grid,
        "    public void updateCategoryData(MovieSort.SortData data) {",
        "    @Override\n    protected int getLayoutResID() {",
        snippet("grid_updateCategoryData.java"),
        "GridFragment.updateCategoryData",
    )
    grid = replace_once(
        grid,
        "            mGridAdapter.setNewData(new ArrayList<>(cachedVideos));\n",
        "            mGridAdapter.setNewData(new ArrayList<>(applyClientFilter(cachedVideos)));\n",
        "GridFragment cached filter",
    )
    grid = replace_method_between(
        grid,
        "    private void updateFilterSummary() {",
        "    private void showCategoryStatus(",
        snippet("grid_updateFilterSummary.java"),
        "GridFragment.updateFilterSummary",
    )
    grid = replace_method_between(
        grid,
        "    private void initData() {",
        "    private void setupGridLayout() {",
        snippet("grid_initData.java"),
        "GridFragment.initData",
    )
    grid = replace_method_between(
        grid,
        "    private void initViewModel() {",
        "    @Override\n    protected void onReload() {",
        snippet("grid_initViewModel.java"),
        "GridFragment.initViewModel",
    )
    if "private List<Movie.Video> applyClientFilter" not in grid:
        grid = replace_once(
            grid,
            "    public boolean showFilter() {\n",
            snippet("grid_applyClientFilter.java") + "    public boolean showFilter() {\n",
            "GridFragment applyClientFilter insertion",
        )
    if "ClientFilter.ensure(mSortData.filters);" not in grid:
        die("GridFragment: ClientFilter.ensure not present")
    if "mCategoryFilter.setVisibility" not in grid:
        die("GridFragment: filter button visibility not restored")
    write(root, grid_rel, grid)

    svm_rel = "app/src/main/java/com/github/tvbox/osc/viewmodel/SourceViewModel.java"
    svm = read(root, svm_rel)
    if "import com.github.tvbox.osc.util.ClientFilter;" not in svm:
        svm = replace_once(
            svm,
            "import com.github.tvbox.osc.util.DefaultConfig;\n",
            "import com.github.tvbox.osc.util.ClientFilter;\n"
            "import com.github.tvbox.osc.util.DefaultConfig;\n",
            "SourceViewModel ClientFilter import",
        )
    if "import java.util.HashSet;" not in svm:
        svm = replace_once(
            svm,
            "import java.util.HashMap;\n",
            "import java.util.HashMap;\nimport java.util.HashSet;\n",
            "SourceViewModel HashSet import",
        )
    svm = replace_method_between(
        svm,
        "    public int getMovieList(MovieSort.SortData sortData, int page) {",
        "    private static String sanitizeHttpUrl(",
        snippet("svm_getMovieList.java"),
        "SourceViewModel.getMovieList",
    )
    if "private void loadSpiderFilteredAll(" not in svm:
        svm = replace_once(
            svm,
            "    private MovieSort.SortFilter getSortFilter(JsonObject obj) {",
            snippet("svm_filter_helpers.java")
            + "    private MovieSort.SortFilter getSortFilter(JsonObject obj) {",
            "SourceViewModel filter helpers insertion",
        )
    write(root, svm_rel, svm)
    print("ported old client-side filter and full-page scanning")


def patch_update_dialog_and_skip(root: Path) -> None:
    """更新弹窗显示 mod 修订号；自动检查被「稍后再说」跳过后不再每次启动都弹。"""
    dialog_rel = "app/src/main/java/com/github/tvbox/osc/ui/dialog/UpdateDialog.java"
    dialog = read(root, dialog_rel)
    if "修订" not in dialog:
        dialog = replace_once(
            dialog,
            '        targetVersion.setText("v" + info.versionName);',
            '        targetVersion.setText("v" + info.versionName + " · 修订 " + info.versionCode);',
            "UpdateDialog revision display",
        )
        write(root, dialog_rel, dialog)

    manager_rel = "app/src/main/java/com/github/tvbox/osc/util/UpdateManager.java"
    manager = read(root, manager_rel)
    if "SKIP_UPDATE_CODE" not in manager:
        manager = replace_once(
            manager,
            "import com.studio.osc.BuildConfig;",
            "import com.orhanobut.hawk.Hawk;\nimport com.studio.osc.BuildConfig;",
            "UpdateManager Hawk import",
        )
        old = (
            "                    info = found;\n"
            "                    ensureDialog();\n"
            "                    dialog.available(info, this::startDownload, this::openBrowser);\n"
        )
        new = (
            "                    info = found;\n"
            "                    ensureDialog();\n"
            "                    if (!manual) {\n"
            "                        if (found.versionCode <= Hawk.get(HawkConfig.SKIP_UPDATE_CODE, 0)) {\n"
            "                            finish(false);\n"
            "                            return;\n"
            "                        }\n"
            "                        dialog.setOnDismissListener(d -> {\n"
            "                            try {\n"
            "                                Hawk.put(HawkConfig.SKIP_UPDATE_CODE,\n"
            "                                        Math.max(Hawk.get(HawkConfig.SKIP_UPDATE_CODE, 0), info.versionCode));\n"
            "                            } catch (Throwable ignored) {\n"
            "                            }\n"
            "                            finish(false);\n"
            "                        });\n"
            "                    }\n"
            "                    dialog.available(info, this::startDownload, this::openBrowser);\n"
        )
        manager = replace_once(manager, old, new, "UpdateManager skip version")
        write(root, manager_rel, manager)

    hawk_rel = "app/src/main/java/com/github/tvbox/osc/util/HawkConfig.java"
    hawk = read(root, hawk_rel)
    if "SKIP_UPDATE_CODE" not in hawk:
        hawk = replace_once(
            hawk,
            '    public static final String AUTO_UPDATE_CHECK = "auto_update_check";\n',
            '    public static final String AUTO_UPDATE_CHECK = "auto_update_check";\n'
            '    public static final String SKIP_UPDATE_CODE = "skip_update_code";\n',
            "HawkConfig skip key",
        )
        write(root, hawk_rel, hawk)


def patch_build_gradle(root: Path) -> None:
    rel = "app/build.gradle"
    text = read(root, rel)
    old = "        if (fingerprint != '195cc65bd18f8e04184423ad84306a9ed9582f4f0be5cf7d26b19371e4bcba62') {\n"
    new = (
        "        def expectedFingerprint = releaseSigning['certSha256'] ?: "
        "'195cc65bd18f8e04184423ad84306a9ed9582f4f0be5cf7d26b19371e4bcba62'\n"
        "        if (fingerprint != expectedFingerprint) {\n"
    )
    if "releaseSigning['certSha256']" not in text:
        text = replace_once(text, old, new, "build.gradle signing check")
    write(root, rel, text)


def add_mod_files(root: Path) -> None:
    layout = root / "app/src/main/res/layout/dialog_live_push.xml"
    raw = root / "app/src/main/res/raw/live_push.html"
    shutil.copyfile(MOD_DIR / "files/dialog_live_push.xml", layout)
    shutil.copyfile(MOD_DIR / "files/live_push.html", raw)
    test_target = root / "app/src/test/java/com/github/tvbox/osc/util/ClientFilterTest.java"
    test_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(MOD_DIR / "files/ClientFilterTest.java", test_target)
    print("added dialog_live_push.xml, live_push.html and ClientFilterTest.java")


def verify_mod_semantics(root: Path) -> None:
    """Fail the sync instead of publishing a build that regressed filters/nav."""
    home = read(root, "app/src/main/java/com/github/tvbox/osc/ui/activity/HomeActivity.java")
    grid = read(root, "app/src/main/java/com/github/tvbox/osc/ui/fragment/GridFragment.java")
    default_config = read(root, "app/src/main/java/com/github/tvbox/osc/util/DefaultConfig.java")
    view_model = read(root, "app/src/main/java/com/github/tvbox/osc/viewmodel/SourceViewModel.java")
    hawk = read(root, "app/src/main/java/com/github/tvbox/osc/util/HawkConfig.java")
    movie_bean = read(root, "app/src/main/java/com/github/tvbox/osc/bean/Movie.java")
    abs_json = read(root, "app/src/main/java/com/github/tvbox/osc/bean/AbsJson.java")
    client_filter = read(root, "app/src/main/java/com/github/tvbox/osc/util/ClientFilter.java")

    checks = [
        ("fixed official categories still replace source categories",
         "OfficialCategoryFeed.buildOfficialCategories" in home),
        ("source category result is not applied", "applyCategoryList(mapped, absXml);" not in home),
        ("filter dialog missing from category grid", "GridFilterDialog" not in grid),
        ("grid filter API missing", "showFilter()" not in grid),
        ("client filter implementation missing",
         not (root / "app/src/main/java/com/github/tvbox/osc/util/ClientFilter.java").is_file()),
        ("grid does not install client filters",
         "ClientFilter.ensure(" not in grid),
        ("grid filter button is forced hidden",
         "mCategoryFilter.setVisibility(mSortData.filters.isEmpty() ? View.GONE : View.VISIBLE);" not in grid),
        ("grid does not filter displayed data locally",
         "private List<Movie.Video> applyClientFilter" not in grid),
        ("source view model does not full-scan spider sources",
         "loadSpiderFilteredAll(" not in view_model),
        ("source view model does not full-scan CMS sources",
         "loadCmsFilteredAll(" not in view_model),
        ("source filters are not copied from source metadata",
         "category.filters = new ArrayList<>(hit.filters);" not in default_config),
        ("spider categories no longer receive selected filters",
         "spider.categoryContent" not in view_model and "sp.categoryContent" not in view_model),
        ("default home layout is not the permanent top navigation",
         "HOME_LAYOUT_DEFAULT = HOME_LAYOUT_APPLE_TV" not in hawk),
        ("immersive layout is not folded to permanent navigation",
         "mode = HawkConfig.HOME_LAYOUT_APPLE_TV;" not in home),
        ("video bean lost vod_class tags field",
         "public String tags;" not in movie_bean),
        ("json parser does not copy vod_class into tags",
         "video.tags = vod_class;" not in abs_json),
        ("client filter does not map cms query params",
         "cmsParam(" not in client_filter),
        ("visibility/probe helper missing in client filter",
         "matchDim(" not in client_filter),
        ("source view model lost server-side-first filter detection",
         "clientOnlyDims(" not in view_model),
        ("cms scan does not receive the current page",
         "loadCmsFilteredAll(batchApi, type, categoryId, homeSourceBean.getKey(), selectedFilters, requestId, startPage, sortData.name)" not in view_model),
        ("genre category redirect missing",
         "resolveGenreId(" not in view_model or "cmsClasses(" not in view_model),
        ("full-coverage window fetch missing",
         "fetchCmsWindow(" not in view_model),
        ("grid does not advance empty filter windows",
         "autoFilterPages < 20000" not in grid),
        ("server-side honor detection missing",
         "cmsDimHonored(" not in view_model),
        ("window fetch lacks synchronous retry",
         "同步补抓" not in view_model),
        ("update dialog does not show mod revision",
         "修订" not in read(root, "app/src/main/java/com/github/tvbox/osc/ui/dialog/UpdateDialog.java")),
        ("update skip persistence missing",
         "SKIP_UPDATE_CODE" not in read(root, "app/src/main/java/com/github/tvbox/osc/util/UpdateManager.java")
         or "SKIP_UPDATE_CODE" not in read(root, "app/src/main/java/com/github/tvbox/osc/util/HawkConfig.java")),
        ("spider scan does not receive the current page",
         "loadSpiderFilteredAll(sp, categoryId, homeSourceBean.getKey(), selectedFilters, requestId, startPage)" not in view_model),
        ("built-in collection sites vanished",
         "EXTRA_SITES = {" not in default_config),
    ]
    failed = [message for message, bad in checks if bad]
    if failed:
        die("; ".join(failed))


def main() -> None:
    if len(sys.argv) != 2:
        die("usage: apply.py <upstream-source-dir>")
    root = Path(sys.argv[1]).resolve()
    if not (root / "app/src/main/AndroidManifest.xml").is_file():
        die(f"not a Z影视 source tree: {root}")
    patch_update_client(root)
    patch_refresh_event(root)
    patch_data_receiver(root)
    patch_control_manager(root)
    patch_input_request(root)
    patch_remote_server(root)
    patch_live_source_manager(root)
    patch_live_activity(root)
    patch_activity_layout(root)
    patch_source_categories_and_nav(root)
    patch_client_side_filter(root)
    patch_extra_sites(root)
    patch_update_dialog_and_skip(root)
    patch_build_gradle(root)
    bump_mod_version_code(root)
    add_mod_files(root)
    verify_mod_semantics(root)
    print("mod applied successfully")


if __name__ == "__main__":
    main()
