# ZMovie-Mod

Z影视（`com.studio.osc`）的自动同步修改版。

- 最新安装包：[Releases](https://github.com/271611347/ZMovie-Mod/releases/latest)
- 当前版本：[Z影视 1.7.33 修改版](https://github.com/271611347/ZMovie-Mod/releases/tag/v1.7.33)

## 功能

- 保留原版界面与应用内更新弹窗。
- 保留修改版功能：直播源管理页的「手机扫码推送直播源」。
- 应用内更新改为读取本仓库 Releases；下载、SHA-256 校验、覆盖安装流程与原版一致。
- GitHub Actions 每 30 分钟检查上游 `zongchenghuan0318/TVBox-fashion-UI` 的正式版；发现新版本后自动下载源码、应用 `mod/` 修改、构建签名 APK，并发布 `v版本号`。
- **同一个签名密钥**用于所有发布，安装后续版本时直接覆盖，配置、直播源、观看记录等应用数据保留。

## 安装

首次从旧修改版切换时，因旧包由另一把调试签名签名，Android 会拒绝覆盖。需卸载旧的修改版后安装本仓库 Release 中的 `Z.apk` 一次；此后本仓库的所有更新都可以在应用内覆盖安装。

也可在应用「设置 → 关于 → 检查更新」或启动时自动弹出的更新窗中下载安装。

## 构建密钥

签名密钥与密码保存在本仓库的 Actions Secrets 中，不进入源码仓库。发布 APK 签名证书的 SHA-256 会固定不变，以支持持续覆盖升级。

## 自动同步

`.github/workflows/sync-upstream.yml` 是唯一工作流。手动触发时可勾选 `force` 强制重建当前上游版本。

修改集中在 `mod/apply.py`，上游发版后若某处源码锚点变化，工作流会失败并停止发布，避免悄悄构建出丢失修改的包。
