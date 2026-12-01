# Jetson AGX Thor 官方系统网络安装

适用设备：NVIDIA Jetson AGX Thor Developer Kit，P4070。
这里部署的是 JetPack 7.0 / Jetson Linux r38.2 官方安装 ISO，Ubuntu 24.04，镜像内核实际为 `6.8.12-tegra`。
这不是 Ubuntu 22.04 / 5.15，也不能用于 Jetson Orin 或普通 x64 电脑。

## 网络启动流程

1. Thor 固件通过 DHCP option 93 报告架构 11（ARM64 UEFI）。
2. 主路由 `192.168.10.1` 分配地址，并指定 TFTP 服务器 `192.168.10.220`。
3. Thor 下载 `efi/thor-ipxeaa64.efi`（iPXE，内置 Thor 菜单），由 iPXE 通过 HTTP 加载内核和 initrd。

   实测（2026-12-01）：Thor 的 UEFI 网卡驱动下，GRUB（签名版与自建版都一样）能发包但收不到包——路由器只看到 GRUB 的 DHCPDISCOVER/OFFER，没有后续 REQUEST，也没有任何 `grub.cfg` 的 TFTP 请求——所以 GRUB 永远取不到菜单。下面关于 GRUB 的说明仅作历史记录；当前路由器分发的是 iPXE。

   iPXE 构建：`thor-ipxe/build.sh`（官方 iPXE git 源码，`bin-arm64-efi/snponly.efi`，用本机 OpenWrt aarch64 工具链交叉编译，菜单由 `thor-ipxe/make-script.py` 从 ISO 原版 grub.cfg 生成并嵌入）。TFTP 中 `efi/thor-ipxeaa64.efi` 是指向 `thor-ipxe/thor-ipxeaa64.efi` 的链接，重新构建无需 sudo。未签名，要求关闭 Secure Boot。安装项提示输入大写 `INSTALL`（iPXE 的 `read`），输入其他内容返回菜单。

   实测（2026-12-01）：Ubuntu 签名的 `grubnetaa64.efi.signed` 在 Thor 上能启动，但取不到启动服务器，直接停在 `grub>`，不会请求 `/grub/grub.cfg`。因此改用 `thor-grub/build.sh` 构建的 `thor-grubaa64.efi`：Ubuntu 官方未签名 ARM64 GRUB 2.12（校验 deb 的 SHA256），内置 `thor-grub/early.cfg`，固定从 `192.168.10.220` 取菜单，必要时先 `net_bootp`。它**未签名，要求 Thor 关闭 Secure Boot**；若出现安全校验错误，把路由器分流改回 `efi/grubnetaa64.efi.signed`，并在 `grub>` 手动输入：`net_bootp` 和 `configfile (tftp,192.168.10.220)/grub/grub.cfg`。

   安装：`sudo install -m 644 thor-grub/thor-grubaa64.efi /home/javen03/data/netboot/tftp/efi/thor-grubaa64.efi`
4. iPXE 内置菜单通过 HTTP 8088 加载官方 ISO 配套的 `casper/Image` 和 `casper/initrd`。
5. initrd 使用 `ip=dhcp url=http://192.168.10.220:8088/thor/jetsoninstaller.iso` 下载完整 ISO 到内存，启动官方安装环境。

NVIDIA 文档的传统 PXE 示例使用 GRUB 和 NFS 根目录。本部署使用 PXE/iPXE 入口，改为 ISO 自带 casper 支持的 HTTP ISO 获取方式，供安装到本机 NVMe 使用；不是把 NFS 根系统误当成已经安装到硬盘。

## 文件位置

| 文件 | 用途 |
|---|---|
| `/home/javen03/data/netboot/iso/jetsoninstaller-r38.2-arm64.iso` | 官方完整安装介质 |
| `http/thor/jetsoninstaller.iso` | 指向上述 ISO 的链接，只公开这一份资源 |
| `http/thor/Image`、`http/thor/initrd` | 从同一 ISO 提取的内核和初始文件系统 |
| `http/thor/original-grub.cfg` | 保存原版菜单，供核对板级参数 |
| `http/thor/SHA256SUMS` | 部署后生成的本地完整性指纹，不冒充官方签名 |
| `tftp/efi/grubnetaa64.efi.signed` | Ubuntu 官方签名 ARM64 网络 GRUB（Thor 上停在 grub>，仅作备用） |
| `tftp/efi/thor-grubaa64.efi` | 内置服务器地址的 ARM64 GRUB（测试备用，不再分发） |
| `tftp/efi/thor-ipxeaa64.efi` | 内置 Thor 菜单的 ARM64 iPXE，路由器实际分发的文件 |
| `tftp/grub/grub.cfg` | GRUB 测试阶段的备用菜单，当前 iPXE 链路不读取它 |
| 路由器 `/etc/dnsmasq.conf` | 新增架构 11 的启动文件分流 |

原有 x86 BIOS 的 `undionly.kpxe`、x64 UEFI 的 `ipxe.efi` 和 HTTP `/boot.ipxe` 菜单保持原样。

## 复现部署

下载来源是 [NVIDIA JetPack 7.0 官方归档页](https://developer.nvidia.com/embedded/jetpack/downloads/archive-7.0)。

```bash
mkdir -p .staging/thor
curl -fL --retry 3 -C - \
  -o .staging/thor/jetsoninstaller-r38.2-arm64.iso \
  'https://developer.nvidia.com/downloads/embedded/L4T/r38_Release_v2.0/release/jetsoninstaller-0.2.0-r38.2-2025-08-22-01-33-29-arm64.iso'

# 编译最终使用的 ARM64 iPXE（先按 thor-ipxe/build.sh 修改工具链路径）
./thor-ipxe/build.sh

sudo python3 scripts/deploy-thor.py \
  --iso .staging/thor/jetsoninstaller-r38.2-arm64.iso \
  --ipxe thor-ipxe/thor-ipxeaa64.efi
```

部署脚本要求 `7z` 和 Python 3.11 或更新版本，校验镜像内关键文件 MD5、核对内核版本及 Thor/NVMe 参数，并确认 iPXE 二进制包含已审核菜单后复制资源。版本变更必须重新检查官方菜单参数，不能混用不同版本的内核和 initrd。现有同名 ISO 会被拒绝覆盖。无需修改 nginx；现有 HTTP 根目录可直接提供新文件。

把 `router/dnsmasq-thor.conf` 中 BEGIN/END 块追加到主路由配置，先备份，执行 `dnsmasq --test` 成功后重启 dnsmasq。不要覆盖原有 DHCP 地址池、静态租约和 x64 分流。

## 设备端操作

1. 网线接到当前 PXE 局域网，开机按 Esc，进入 Boot Manager。
2. 选择对应有线网卡的 **UEFI PXEv4**。
3. 应出现 iPXE Thor 菜单，默认光标在 `Rescue shell`。菜单无倒计时，不会自动启动任何项。
4. 可先选 `rescue shell` 检查硬件；它使用官方 rescue 参数，不启动安装服务，无需密码。
5. 要安装时选 `!! INSTALL JetPack 7.0 - ERASES /dev/nvme0n1`。iPXE 提示后输入大写 `INSTALL`，输入其他内容返回菜单。官方安装项包含 `autoinstall` 和 `force-bootdisk=nvme0n1`，**确认后不会再有磁盘确认**，安装器会直接覆盖 `/dev/nvme0n1`。
6. 等待约 3.9 GiB ISO 下载完成。安装会覆盖该 NVMe；重要数据应先备份。安装完成后从 NVMe 启动，完成 NVIDIA 初次配置。

UEFI 固件版本会影响 r38.2 安装器显示。若设备已经升级到 r38.2.x、再次安装时黑屏，按 [NVIDIA 固件与 ISO 兼容说明](https://docs.nvidia.com/jetson/agx-thor-devkit/user-guide/latest/twa_uefi_iso_compatibility.html) 核对显示交接配置。不要为解决黑屏盲目回刷固件。

## 检查与定位

```bash
curl -fI http://192.168.10.220:8088/thor/jetsoninstaller.iso
curl -fI http://192.168.10.220:8088/thor/Image
curl -fI http://192.168.10.220:8088/thor/initrd
curl --max-time 20 -o /tmp/thor-ipxe-check.efi \
  tftp://192.168.10.220/efi/thor-ipxeaa64.efi
sudo journalctl -u netboot-tftp --since '5 minutes ago'
sudo tail -n 30 /var/log/netboot/access.log
```

- 卡在 `Start PXE over IPv4`：检查 DHCP OFFER 是否包含 `.220` 和 ARM64 文件名；仅能分配 IP 不代表已正确分发启动文件。
- 进入 GRUB 命令行：路由器仍在分发旧的 GRUB 文件；检查 boot filename 是否已经改为 `efi/thor-ipxeaa64.efi`。
- HTTP 404：检查以上三个 HTTP 资源。
- 内核启动后不能联网：检查当前网口驱动、内核 DHCP 与 ISO 下载日志；UEFI 阶段联网不代表 Linux 驱动已经正常。
- `Security Violation`：记录设备 Secure Boot 状态和证书信任链。签名 GRUB 仍要求固件或 shim 信任其签名，不能仅凭文件名断定任意固件都接受。

进入安装好的系统后验证：

```bash
uname -a
cat /etc/os-release
cat /etc/nv_tegra_release
nvidia-smi
```

资源部署和 HTTP/TFTP 校验不等同于已完成目标设备实机安装；实机安装结果需以上输出确认。

## 回滚

删除主路由新增的 `BEGIN NETBOOT THOR ARM64` 到 `END NETBOOT THOR ARM64` 块，检查 dnsmasq 语法并重启。Thor 新文件可以保留，也可在确认无客户端下载后删除；原有 Windows、PE、Ubuntu x64 配置无需回滚。部署前的同名启动文件保存在 `netboot/backups/thor-时间戳/`。

参考：[NVIDIA r38.2 PXE 文档](https://docs.nvidia.com/jetson/archives/r38.2/DeveloperGuide/SD/FlashingSupportJetsonThor.html)、[NVIDIA HTTP ISO 安装说明](https://docs.nvidia.com/jetson/archives/r39.2.1/DeveloperGuide/SD/FlashingSupportJetsonThor.html)。后者是较新版本文档；本部署另外检查了 r38.2 initrd 中的 HTTP ISO 支持，并保留 r38.2 自带的板级参数。
