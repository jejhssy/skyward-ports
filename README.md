# Skyward on MediaTek — Redmi Note 10 Pro 5G (chopin) & OPPO K10 5G (pgjm10)

把 [kirklin/skyward](https://github.com/kirklin/skyward)（Rust 写的 Android recovery）
移植到两台联发科天玑手机上。基于上游 **v0.5.2**，源码改动以 patch 形式保存在本仓库。

进 recovery、自动解密并挂载 `/data`（f2fs，可读写）、屏幕与触摸可用。

| 设备 | codename | SoC | 引导模式 |
|---|---|---|---|
| 红米 Note 10 Pro 5G | `chopin` | 天玑 1100 (MT6893) | 外部模式：boot 引导 + rescue 分区放本体 |
| OPPO K10 5G | `pgjm10` | 天玑 8000-MAX (MT6895) | 全 ramdisk 模式：全部塞进 vendor_boot |

## 仓库结构

```
patches/0001-mediatek-port.patch   # 相对上游 v0.5.2 的全部代码改动（35 个文件）
devices/chopin.toml                # 红米 Note 10 Pro（fb0 / simple-framebuffer）
devices/pgjm10.toml                # OPPO K10 5G（KMS，fb=false）
tools/repack_vendor.py             # 替换 OPPO/MTK vendor_boot v3/v4 的 ramdisk（LZ4）
dist/chopin-SHA256SUMS             # 已构建产物的校验和
dist/pgjm10-SHA256SUMS
```

## 两台机器解密 `/data` 的路子完全不同

`/data` 是 dm-default-key + FBE。解密 = 把 `/metadata/vold/metadata_encryption/key`
里的 `keymaster_key_blob` 交给 TEE 解出 64 字节密钥，再建 dm-default-key 挂载。差别在"怎么交给安全世界"：

- **chopin（MTK keymaster 4.0 HIDL）**：直连 HAL 对任何 blob 都回 `-33 INVALID_KEY_BLOB`，
  **只能走 keystore2**：`getSecurityLevel(TEE)` → `createOperation`，`KeyDescriptor` 的
  `domain=BLOB`、`nspace=VOLD_NAMESPACE`。parcel 头必须是 `SYST`（`RECO` 会被拒）。
  AIDL 编码在 `crates/skyward-crypto/src/keystore2.rs`，binder 编码在 `skyward-binder/src/parcel.rs`。
- **pgjm10（Trustonic KeyMint AIDL）**：不需要 keystore2，直接调 vendor 的 KeyMint AIDL。
  （这台机上的 keystore2 会 SIGABRT：Android 14 的 keystore2 对 vendor 的 V1 keymint，已改成失败只记日志。）

## 从源码构建

```bash
git clone --branch v0.5.2 https://github.com/kirklin/skyward.git skyward
cd skyward
git apply --check /path/to/patches/0001-mediatek-port.patch
git apply /path/to/patches/0001-mediatek-port.patch

cargo ndk -t arm64-v8a build --release -p skyward -p skyward-pack -p skyward-system-init --features sdcardfs
```

产物在 `target/aarch64-linux-android/release/{skyward,skyward-pack,system-init}`。
- chopin：`skyward-pack` 打出 `chopin-skyward-boot.img`（boot 分区 ≤32MiB）与 `chopin-rescue.img`。
- pgjm10：`tools/repack_vendor.py <原厂 vendor_boot> <新 cpio> <out.img>` 换 ramdisk。

## 刷入

预构建产物见 [Releases](https://github.com/jejhssy/skyward-ports/releases)。

### chopin（`fastboot boot` 不支持，必须刷）

```bash
adb reboot bootloader
fastboot flash rescue rescue.img
fastboot flash boot   chopin-skyward-boot.img
fastboot reboot              # 正常开机（此时无 root）
adb reboot recovery          # 进 Skyward，才会解密 /data
```

不进 recovery 时 `/data` 不会被挂载，这是设计如此。

免刷 boot 更新主程序（进 Skyward 后）：

```bash
adb push skyward /tmp/skyward.new
adb shell "rm -f /skyward/recovery; cp /tmp/skyward.new /skyward/recovery; chmod 755 /skyward/recovery"
adb shell setprop ctl.restart recovery
```

回官方系统：`fastboot flash boot <Magisk 修补过的 boot.img>`（用官方原版 boot.img 会丢 root）。

### pgjm10

```bash
fastboot flash vendor_boot_a pgjm10-skyward-vendor_boot.img
fastboot reboot recovery
```

回正常系统：刷回自己备份的官方 `vendor_boot_a.img`，或直接 `fastboot reboot`。
（`vendor_boot` 是共享分区，正常开机也会读这份 ramdisk；服务已在 rc 里隔离，实测不影响开机。）

## 产物校验

镜像较大，放在 Release 里。sha256：

```
# chopin
79b9839e0f0f4f9ce16dbd9a14109c4761340683915230fc336138117103d046  chopin-skyward-boot.img
1a30d719826c30ff5ae2b68df1e9e5cce6cbf497a1cae55ab83ca1ca9ea0f5d0  rescue.img
17af9128c7ecc90241a59455f87af6d57704978cb92d5db221c50e1bc160910a  skyward
c43cbef361f54fc24bd72e8375fa0d59c74b9ae1de04104a39ea6d1ff23c5757  system-init
# pgjm10
2ddf3182d40a728557f967d6ff9f0ddfb675444ece3d1183f85fb7e347a931c3  pgjm10-skyward-vendor_boot.img
```

## 已知限制

- chopin 设了锁屏密码的用户，需要先在 Skyward 里输密码过 gatekeeper 校验才能打开 CE
  （spblob 在 keystore2 的 SELinux namespace 103，要先 `android.security.authorization.addAuthToken`，
  否则 `-26 KEY_USER_NOT_AUTHENTICATED`）。
- pgjm10 若没有设锁屏密码，用户 0 的 CE 物理上打不开，属正常现象。
- 会覆盖厂商 recovery 本体（chopin 的 rescue、pgjm10 的 vendor_boot ramdisk），刷前请备份原分区。
- 实测基线：chopin Android 12 / MIUI 13，pgjm10 Android 14 / ColorOS；其他固件版本未验证。
- 基于上游 v0.5.2。上游已到 v0.6.x，rebase 时 `crates/skyward-crypto` 与 `skyward-binder` 冲突较多。

## 许可

代码改动跟随上游 [kirklin/skyward](https://github.com/kirklin/skyward) 的许可；设备配置与工具由本项目作者编写。
