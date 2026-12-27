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
CONFIG = json.loads((MOD_DIR / "config.json").read_text(encoding="utf-8"))
OWNER, REPO = CONFIG["repo"].split("/", 1)
REPO_URL = f"https://github.com/{OWNER}/{REPO}"
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}"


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
    print("added dialog_live_push.xml and live_push.html")


def verify_mod_semantics(root: Path) -> None:
    """Fail the sync instead of publishing a build that regressed filters/nav."""
    home = read(root, "app/src/main/java/com/github/tvbox/osc/ui/activity/HomeActivity.java")
    grid = read(root, "app/src/main/java/com/github/tvbox/osc/ui/fragment/GridFragment.java")
    default_config = read(root, "app/src/main/java/com/github/tvbox/osc/util/DefaultConfig.java")
    view_model = read(root, "app/src/main/java/com/github/tvbox/osc/viewmodel/SourceViewModel.java")
    hawk = read(root, "app/src/main/java/com/github/tvbox/osc/util/HawkConfig.java")

    checks = [
        ("fixed official categories still replace source categories",
         "OfficialCategoryFeed.buildOfficialCategories" in home),
        ("source category result is not applied", "applyCategoryList(mapped, absXml);" not in home),
        ("filter dialog missing from category grid", "GridFilterDialog" not in grid),
        ("grid filter API missing", "showFilter()" not in grid),
        ("source filters are not copied from source metadata",
         "category.filters = new ArrayList<>(hit.filters);" not in default_config),
        ("spider categories no longer receive selected filters",
         "spider.categoryContent" not in view_model and "sp.categoryContent" not in view_model),
        ("default home layout is not the permanent top navigation",
         "HOME_LAYOUT_DEFAULT = HOME_LAYOUT_APPLE_TV" not in hawk),
        ("immersive layout is not folded to permanent navigation",
         "mode = HawkConfig.HOME_LAYOUT_APPLE_TV;" not in home),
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
    patch_build_gradle(root)
    bump_mod_version_code(root)
    add_mod_files(root)
    verify_mod_semantics(root)
    print("mod applied successfully")


if __name__ == "__main__":
    main()
