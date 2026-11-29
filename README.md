# LOS24 for lmi（Redmi K30 Pro / POCO F2 Pro）

在 GitHub Actions 上构建 LineageOS 24.0（Android 17）for lmi（sm8250）。

## 背景：为什么不用 repo sync

GitHub 免费 runner 清理后只有约 42G 可用磁盘，而 `repo sync` 拉全树（含 git 历史）需要 60–100G，必然写满。本方案借鉴 [gmankab/lineage](https://github.com/gmankab/lineage) 已在 GHA 上跑通 LOS24 的做法，用三招绕开限制：

1. **tar.gz 快照下载**：`scripts/lineage-download.py` 解析官方 manifest，用 codeload 下载每个项目的源码快照（无 `.git` 历史），体积大幅缩小。
2. **Btrfs + zstd:3 压缩**：`source.btrfs` 是 140G 稀疏 loop 文件，压缩挂载后源码实际占用远小于逻辑大小。
3. **ZRAM 48G swap**：用内存压缩出交换空间，缓解 runner 16G 内存在编译期 OOM。

runner 用 `ubuntu-26.04`（比 22.04 空间更宽裕）。

## 设备适配（local_manifests/lineage24_lmi.xml）

- 平台底座全部走 LineageOS 官方 `lineage-24.0` 分支
- lmi 设备树：`kafuzhi/android_device_xiaomi_lmi` 的 `lineage-24.0` 分支（fork）
- vendor blob 无 24.0，沿用 23.2（proprietary 文件与平台版本无关）

## 使用

1. 仓库已是 public，直接到 Actions 页面运行 `build-los24-lmi`。
2. 选 `mode`：
   - `sync-only`：只下载源码快照，验证 manifest/项目是否都能拉到（约 20–40 分钟）。
   - `full`：全量编译，产出 `lineage-24.0-*.zip`（约 1–3 小时）。
3. `jobs` 并行度：16G 内存建议保持 `4`，拉高会 OOM。

编译产物通过 Actions artifact 上传，保留 14 天。

## 目录结构

```
.github/workflows/build-los24.yml   # 主 workflow
.github/actions/zram/               # ZRAM swap composite action
.github/actions/btrfs/              # 压缩 Btrfs composite action
scripts/lineage-download.py         # 源码快照下载脚本
local_manifests/lineage24_lmi.xml   # lmi 设备适配 manifest
```

## 已知限制

- 若某个项目在 codeload 上 404（分支名带 tag 等），脚本会尝试用 `git ls-remote` 解析 commit 再下载。
- chromium webview 的 git-lfs 大文件会单独从 `review.lineageos.org` 拉取。
- full 编译默认用 AOSP 测试密钥签名（test-keys），如需 release-keys 需自行加 `vendor/lineage-priv/keys`。
