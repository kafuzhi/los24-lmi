# LineageOS 24.0 (Android 17) for lmi — GitHub Actions 构建

为红米 K30 Pro / POCO F2 Pro（lmi，骁龙 sm8250）通过 GitHub Actions 构建 LineageOS 24.0。

## 背景

- 官方 lmi 设备树止于 `lineage-23.2`（Android 16），**没有** 24.0 分支
- 但官方 `sm8250-common`、`kernel_xiaomi_sm8250`、`hardware_xiaomi` **都有** `lineage-24.0` 分支
- 同平台设备（enuma / elish / apollon）已有人做出非官方 LOS24，证明底座可用
- 因此只需把 lmi 设备树 rebase 到 24.0（改动很小，平台适配都在 common 里）

## 组成

| 文件 | 作用 |
|---|---|
| `.github/workflows/build-los24.yml` | 构建 workflow（sync-only 验证 / full 全量编译） |
| `local_manifests/lineage24_lmi.xml` | 设备树 + 平台件 + vendor 的分支映射 |

配套 fork 的设备树：`kafuzhi/android_device_xiaomi_lmi` 的 `lineage-24.0` 分支。

## 用法

1. 把本仓库推到 GitHub（私有/公开均可，私有注意 Actions 分钟数）
2. Actions → **build-los24-lmi** → Run workflow
   - 第一次选 `sync-only`：只验证所有源码能否正确同步（约 10-20 分钟），低风险
   - 确认 sync 无误后选 `full`：全量编译（1-3 小时，6h 硬超时）
3. 编译完成后从 Artifacts 下载 `lineage-24.0-lmi` zip

## 风险与已知点

- **vendor blob** 用 23.2（proprietary 不跟平台版本），若 24.0 有 vendor 接口变化可能需要调整
- 首次 build 大概率会报设备树适配错误，看 `build.log` 第一条 `error:` 迭代修
- ccache 跨 run 缓存，第二次编译会快很多
- 刷机前需解锁 bootloader、刷入匹配固件；本仓库不负责刷机指导
