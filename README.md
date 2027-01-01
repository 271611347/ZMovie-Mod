# ZMovie-Mod

Z影视（`com.studio.osc`）的自动同步修改版。

- 最新安装包：[Releases](https://github.com/271611347/ZMovie-Mod/releases/latest)
- 当前版本：[Z影视 1.7.33 修改版](https://github.com/271611347/ZMovie-Mod/releases/tag/v1.7.33)（mod 版本码 334）

## 功能

- 保留原版界面与应用内更新弹窗。
- 保留修改版功能：直播源管理页的「手机扫码推送直播源」。
- **筛选修复（v336）**：每个分类都有 年份 / 地区 / 类型 三项筛选，逻辑见下。
- 首页导航默认常驻顶部，不自动隐藏。
- 应用内更新改为读取本仓库 Releases；下载、SHA-256 校验、覆盖安装流程与原版一致。
- GitHub Actions 每 30 分钟检查上游 `zongchenghuan0318/TVBox-fashion-UI` 的正式版；发现新版本后自动下载源码、应用 `mod/` 修改、构建签名 APK，并发布 `v版本号`。
- **同一个签名密钥**用于所有发布，安装后续版本时直接覆盖，配置、直播源、观看记录等应用数据保留。

## 筛选（年份 / 地区 / 类型）怎么工作

1. 「类型」先查源站 `ac=list` 的分类目录，把 `动作` 映射到源站自己的题材分类 id（如 `动作片 → t=9`），直接替换请求里的 `t`；不再发送 `class=` 参数（实测 `t=电影&class=动作` 会让 maccms 返回 0 条）。该目录按源缓存。
2. 年份、地区映射成 CMS 参数 `year`、`area` 随列表请求发送；源自带筛选键也原样发送。
3. 拿首页返回探测：某个维度上有任意一条命中，就认为源站认这个参数，直接用源站结果并沿用原生分页（快、准）。
4. 源站忽略参数时改成「窗口全量覆盖」：一页 UI 并发取源站 8 页（spider 3 页）并在本地过滤，超时页同步补抓两轮，空窗口自动推进到下一个，直到扫完源站全部分页；**没有页数上限、没有命中数上限**，所有分页都能筛到。
5. 本地匹配英文写法也认（USA/UK/Japan/Action/Comedy…，统一转小写比较），避免因字段是英文而漏判。
4. 本地过滤是「有证据才排除」：
   - 年份：`year` 字段 → 片名/备注里的 4 位年份 → 仍没有则放行；
   - 地区：`area` 字段 → 题材/语言推导（国产剧→大陆、粤语→香港、日语→日本…）→ 仍没有则放行；
   - 类型：`type_name` + `vod_class` 题材串（`Movie.Video.tags`），`国产剧` 这类纯分类名不算题材信息，判为未知放行。
5. 源自带的筛选项（JSON 源的 `filters`）同样会作为查询参数发给 CMS 源。

相关文件：`mod/files/ClientFilter.java`、`mod/files/snippets/svm_filter_helpers.java`、
`mod/files/snippets/svm_getMovieList.java`、`mod/files/ClientFilterTest.java`。

## 影视源

- `sources/candidates.json` 是候选采集站清单。
- `.github/workflows/sources-health.yml` 每 6 小时探活一次（`ac=list` 要有 ≥4 个分类，`ac=detail&pg=1` 要有数据），
  通过的结果按延迟排序写进 `sources/live.json`（保留最快 10 个），同时更新 `sources/status.md`，有变化就提交。
- 构建时 `mod/apply.py` 把 `sources/live.json` 注入 `DefaultConfig.EXTRA_SITES`，成为安装包内置采集源。
- 想让新源立刻进包：Actions 里手动跑 `Sync upstream and release mod`，勾选 `force`（同 tag 覆盖上传）。

## 安装

首次从旧修改版切换时，因旧包由另一把调试签名签名，Android 会拒绝覆盖。需卸载旧的修改版后安装本仓库 Release 中的 `Z.apk` 一次；此后本仓库的所有更新都可以在应用内覆盖安装。

也可在应用「设置 → 关于 → 检查更新」或启动时自动弹出的更新窗中下载安装。

## 构建密钥

签名密钥与密码保存在本仓库的 Actions Secrets 中，不进入源码仓库。发布 APK 签名证书的 SHA-256 会固定不变，以支持持续覆盖升级。

## 自动同步

- `.github/workflows/sync-upstream.yml`：上游发版后自动构建发布；手动触发勾选 `force` 可原地重建当前版本（先构建成功再覆盖上传，构建失败不会删掉旧 Release）。
- `.github/workflows/sources-health.yml`：采集源探活与 `sources/live.json` 刷新。

修改集中在 `mod/apply.py`，上游发版后若某处源码锚点变化，工作流会失败并停止发布，避免悄悄构建出丢失修改的包。
`verify_mod_semantics()` 会检查筛选链路（参数映射、服务端优先探测、vod_class 保留、内置源非空）是否都还在。
