# LOS24 for lmi（Redmi K30 Pro / POCO F2 Pro）

在 GitHub Actions 上用**标准 LineageOS 流程**构建 LineageOS 24.0（Android 17）for lmi（sm8250）。

## 方案：参考 binbin323 的 cas 路径

官方 cas（小米10 Ultra，同为 sm8250）由维护者 binbin323 用「从同平台 cmi rebrand + 官方标准编译」的方式跑通 24.0。lmi 完全同构，照此办理：

1. **标准 `repo sync`**：直接 `repo init -b lineage-24.0` 拉官方全树，用 local_manifest 覆盖设备树/vendor。不再用 tar.gz 快照（快照缺失 SISO/DTBO 所需的生成物，导致 `Path is outside directory` 等错误）。
2. **Btrfs + zstd:3 压缩**：`source.btrfs` 是 140G 稀疏 loop 文件，压缩挂载后全树实际占用约 56G，放进清盘后 runner 的可用空间。
3. **ZRAM 48G swap**：用内存压缩出交换空间，缓解编译期 OOM。

runner 用 `ubuntu-26.04`（比 22.04 空间更宽裕）。

## 设备适配（local_manifests/lineage24_lmi.xml）

- 平台底座（device/kernel/hardware sm8250-common）全部走官方 `lineage-24.0`
- 内核 `lineage-24.0` 已含 `lmi.config`，无需移植
- lmi 设备树：`kafuzhi/android_device_xiaomi_lmi` 的 `lineage-24.0` 分支，内容 = 官方 lmi 树（已移除早期 DTBO workaround）
- vendor blob 无 24.0，沿用 23.2（proprietary 文件与平台版本无关）

### 硬件事实核对（避免移植时误配）

K30 Pro / POCO F2 Pro（lmi）实测硬件：

- **屏下光感指纹**：`TARGET_HAS_UDFPS := true`、`fingerprint.goodix_fod.so`(FOD=屏下)、`vendor.prop` 里 `persist.vendor.fingerprint.type=udfps_optical`、坐标 `540|1756|101`。UDFPS 由 sm8250-common 的 `libudfpshandler` 支持，不需要 cmi 的 `init.device.rc`。
- **无无线充电 / 无反向无线充电**：只有 30/33W 有线快充。所以 **cmi 的 PowerShare rootdir 段不能照搬**。
- 弹出式前置摄像头：lmi 特有的 `vendor.xiaomi.hardware.motor@1.0-*`，移植时必须保留。

对照 cmi（Mi 10 Pro，rebrand 源）：cmi 有无线反充、屏下指纹坐标 `540|1907|99`，其 `init.device.rc` 用 `ro.boot.hwlevel` 覆盖坐标——这些都是 cmi 特有，lmi 一律不搬。lmi 设备树保持官方原样即可。

## 使用

### 方式一：本地编译（推荐，快）

硬件建议：**16 核 CPU / 32G 内存 / 300G+ 可用空间**。内存不够就加 16G swap。

Windows 用户先装 WSL2（Ubuntu 24.04）或 Linux 双系统。**别在 `/mnt/c` 下编译**（大小写不敏感 + I/O 慢，AOSP 必报错）。WSL 在 Windows 用户目录建 `.wslconfig`：
```ini
[wsl2]
memory=28GB
processors=14
swap=16GB
```
改完 `wsl --shutdown` 重启生效。

```bash
# 1. 装 repo 工具
mkdir -p ~/bin
curl -sSL https://storage.googleapis.com/git-repo-downloads/repo > ~/bin/repo
chmod a+x ~/bin/repo && export PATH=~/bin:$PATH

# 2. 拉配置仓库
git clone https://github.com/kafuzhi/los24-lmi.git && cd los24-lmi

# 3. 初始化官方 LOS24.0 全树
mkdir -p lineage-src && cd lineage-src
repo init -u https://github.com/LineageOS/android.git -b lineage-24.0 --git-lfs --depth=1

# 4. 放入 lmi 适配 manifest（关键，不能漏）
mkdir -p .repo/local_manifests
cp ../local_manifests/lineage24_lmi.xml .repo/local_manifests/

# 5. 同步全树（约 150-200G，断了重跑同命令会续传）
repo sync -c -j8 --force-sync --no-clone-bundle --no-tags

# 6. 编译
source build/envsetup.sh
breakfast lmi
m bacon -j12
```

产物在 `out/target/product/lmi/lineage-24.0-*.zip`。

> 第 4 步的 manifest 不能漏，否则拉的是官方全树、没有 lmi 设备树，编译必报错。
> `--depth=1` 是浅克隆省空间；要查提交历史就去掉它重新 `repo init`。
> 32G 内存编译 Android 17 偏紧，务必开 swap。

### 方式二：GitHub Actions（不用本地环境）

1. Fork 本仓库，到 Actions 页面运行 `build-los24-lmi`。
2. 选 `mode`：
   - `sync-only`：只 `repo sync`，验证 manifest/项目是否都能拉到（约 30–60 分钟）。
   - `full`：全量编译，产出 `lineage-24.0-*.zip`（约 2–4 小时）。
3. `jobs` 并行度：runner 4 核，默认 `4`。

编译产物通过 Actions artifact 上传，保留 14 天。

> ⚠️ 目前 `full` 模式尚未跑通：会卡在 soong 的 `Path is outside directory` 报错（见 Issues）。本地方式不受此影响。

## 为什么这套能出 24.0 包：与官方 cas 的同构对照

小米10 Ultra（`cas`，同为 sm8250）的官方 `lineage-24.0` **正在 hudson 每周出包**（`cas userdebug lineage-24.0 W`）。本方案就是照它做，逐组件对照如下：

| 组件 | cas（官方 24.0 出包中） | 本方案 lmi | 是否一致 |
|---|---|---|---|
| 设备树 24.0 分支 | = 23.2（identical，0 改动） | = 23.2（identical，0 改动） | ✅ 同套路 |
| sm8250-common | lineage-24.0 | lineage-24.0 | ✅ |
| kernel sm8250 | lineage-24.0 | lineage-24.0 | ✅ |
| hardware/xiaomi | lineage-24.0 | lineage-24.0 | ✅ |
| vendor sm8250-common | lineage-24.0 | lineage-24.0 | ✅ |
| vendor 设备专属 | lineage-24.0（内容仍 = 23.2） | lineage-23.2（仓库无 24.0 分支） | ⚠️ 内容等价 |

**关键结论（打消"设备树 0 diff 是不是隐患"的疑虑）**：

1. **24.0 的适配全在平台件（sm8250-common / kernel / hardware），不在设备树**。cas 的 24.0 设备树跟 23.2 一字不差，照样每周出包——所以 lmi 设备树保持 23.2 原样是**正确做法**，不是偷懒。
2. **vendor blob 与 Android 版本无关**。cas 的 `lineage-24.0` vendor 分支内容与 23.2 完全相同（只是挂了个 24.0 分支名）；lmi vendor 仓库没有 24.0 分支，用 23.2 内容等价，无实质差别。
3. cas 设备树里那些相机/音频（ACDB）/qdcm 校准 commit 是**cas 机器专属的 blob 适配**，lmi 不适用、也不该照搬（如同 cmi 的无线反充、指纹坐标不能搬）。

> 所以"full 从没跑通"的原因**不是配置不对**，而是 GHA 的两个环境坑：4 核撞 360 分钟硬墙、out 目录被挪到源码树外触发 `Path is outside directory`。本地编译（out 在源码树内、机器够强）两个坑都绕开，走的就是 cas 已验证的同构路径。

## 目录结构

```
.github/workflows/build-los24.yml   # 主 workflow：repo sync + breakfast lmi + m bacon
.github/actions/zram/               # ZRAM swap composite action
.github/actions/btrfs/              # 压缩 Btrfs composite action
local_manifests/lineage24_lmi.xml   # lmi 设备适配 manifest
```

## 已知限制

- full 编译默认用 AOSP 测试密钥签名（test-keys），如需 release-keys 需自行加 `vendor/lineage-priv/keys`。
- `repo sync` 偶发网络失败，workflow 内自动重试最多 3 轮。
