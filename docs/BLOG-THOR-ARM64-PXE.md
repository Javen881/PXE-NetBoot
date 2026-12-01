# 在现有 PXE 环境中增加 ARM64：为 NVIDIA Jetson AGX Thor 部署 JetPack 7.0 网络安装

> 本文记录一次真实部署。原环境已经可以安装 Windows、WinPE 和 x86_64 Ubuntu，现在增加 NVIDIA Jetson AGX Thor（P4070）的 ARM64 网络安装，同时保留原有 BIOS、x64 UEFI 启动链。

## 一、先确认硬件和系统版本

设备标签是 `NVIDIA Jetson AGX Thor Developer Kit`，型号 P4070。它虽然属于 ARM64，但不能直接套用普通 ARM64 Ubuntu，也不能沿用 Jetson Orin 的系统组合。

本次使用的官方组合是：

| 项目 | 实际版本 |
|---|---|
| 硬件 | NVIDIA Jetson AGX Thor Developer Kit（P4070） |
| JetPack | 7.0 |
| Jetson Linux | r38.2 |
| 用户空间 | Ubuntu 24.04 LTS |
| 镜像内核 | Linux `6.8.12-tegra` |
| 安装镜像 | `jetsoninstaller-0.2.0-r38.2-2025-08-22-01-33-29-arm64.iso` |
| 目标磁盘 | `/dev/nvme0n1` |

Thor 的官方软件栈不是 Ubuntu 22.04 + Linux 5.15。后者属于 JetPack 6 / Jetson Orin 一代的典型组合。给 Thor 强行加载通用 Ubuntu ARM64 内核，即使能够进入 EFI 引导，也很可能缺少板级固件、设备树、显示、存储和 NVIDIA 驱动支持。

官方资料：

- [JetPack 7.0 下载与版本说明](https://developer.nvidia.com/embedded/jetpack/downloads/archive-7.0)
- [Jetson Linux r38.2：Thor PXE 配置](https://docs.nvidia.com/jetson/archives/r38.2/DeveloperGuide/SD/FlashingSupportJetsonThor.html)
- [Jetson AGX Thor 固件与 ISO 兼容说明](https://docs.nvidia.com/jetson/agx-thor-devkit/user-guide/latest/twa_uefi_iso_compatibility.html)

## 二、最终网络启动链

现场网络如下：

```text
Jetson AGX Thor
   │  DHCP/PXE，UEFI ARM64，option 93 = 11
   ▼
主路由 192.168.10.1（dnsmasq）
   │  返回 TFTP Server 192.168.10.220
   │  返回 efi/thor-ipxeaa64.efi
   ▼
PXE 服务器 192.168.10.220
   ├─ UDP 69/TFTP：发送 ARM64 iPXE
   └─ TCP 8088/HTTP：发送 Image、initrd 和约 3.9 GiB 官方 ISO
          │
          ▼
   iPXE 菜单 → rescue 或确认后安装到 NVMe
```

这里有两个 DHCP 阶段：

1. Thor 固件第一次 DHCP，用 option 93 告诉服务器自己是架构 11（ARM64 UEFI），路由器据此返回 ARM64 启动程序。
2. ARM64 iPXE 启动后再次 DHCP，然后通过 HTTP 下载内核和 initrd。Linux initrd 启动后第三次获取网络配置，再用 `url=` 下载完整安装 ISO。

TFTP 只负责体积较小的首阶段 EFI 文件。52 MiB 内核、41 MiB initrd 和 3.92 GiB ISO 全部通过 HTTP 传输，避免用 TFTP 搬运大文件。

## 三、现有 x86/x64 PXE 为什么不识别 Thor

原路由器只有这些架构匹配：

```ini
dhcp-match=set:netboot_bios,option:client-arch,0
dhcp-match=set:netboot_efi64,option:client-arch,7
dhcp-match=set:netboot_efi64,option:client-arch,9
```

Thor 发出的 DHCP 报文是：

```text
Vendor-Class: PXEClient:Arch:00011:UNDI:003016
Client System Architecture: 11
```

因此路由器虽然会分配 IP，却没有合适的启动文件可返回。屏幕就一直停在：

```text
Start PXE over IPv4
```

“获得 DHCP 地址”和“获得 PXE 启动文件”是两件事。排查时必须同时查看 DHCP OFFER 中的 `next-server` 和 boot filename。

## 四、准备 NVIDIA 官方镜像

下载镜像：

```bash
mkdir -p /home/javen03/data/PXE/.staging/thor

curl -fL --retry 3 -C - \
  -o /home/javen03/data/PXE/.staging/thor/jetsoninstaller-r38.2-arm64.iso \
  'https://developer.nvidia.com/downloads/embedded/L4T/r38_Release_v2.0/release/jetsoninstaller-0.2.0-r38.2-2025-08-22-01-33-29-arm64.iso'
```

从同一份 ISO 提取内核、initrd 和 NVIDIA 原始启动参数。不要从另一个 Ubuntu ISO 拼接内核或 initrd：

```bash
mkdir -p /tmp/thor-iso

7z x -y -o/tmp/thor-iso \
  /home/javen03/data/PXE/.staging/thor/jetsoninstaller-r38.2-arm64.iso \
  casper/Image casper/initrd boot/grub/grub.cfg md5sum.txt

file /tmp/thor-iso/casper/Image
strings /tmp/thor-iso/casper/Image | grep -m1 'Linux version'
```

本次结果：

```text
Linux kernel ARM64 boot executable Image, little-endian, 4K pages
Linux version 6.8.12-tegra ... aarch64 ...
```

部署后的目录：

```text
/home/javen03/data/netboot/
├── iso/
│   └── jetsoninstaller-r38.2-arm64.iso
├── http/thor/
│   ├── Image
│   ├── initrd
│   ├── jetsoninstaller.iso -> ../../iso/jetsoninstaller-r38.2-arm64.iso
│   ├── original-grub.cfg
│   └── SHA256SUMS
└── tftp/efi/
    └── thor-ipxeaa64.efi
```

本机实际 ISO 指纹是：

```text
0d60a4eac82f21f3e9d715761f9bf3c64fb0b3795cc5293130c777951669dd48
```

这个值用于确认部署前后的本地文件一致；它不是本文代替 NVIDIA 发布的官方校验声明。

## 五、为什么最终选择 ARM64 iPXE

NVIDIA 文档给出的传统方案是：

```text
UEFI PXE → grubnetaa64.efi.signed → TFTP kernel/initrd → NFS root
```

本次先后试过 Ubuntu 签名版 `grubnetaa64.efi.signed` 和内嵌服务器地址的自建 ARM64 GRUB。实机现象一致：EFI 文件能下载和执行，但 GRUB 不能在这台 Thor 的 UEFI 网络接口上完成后续接收，最终停在 `grub>`，服务器也看不到它请求 `grub.cfg`。

改用 ARM64 iPXE 的 SNP 驱动后，实机成功完成：

- TFTP 获取 `thor-ipxeaa64.efi`；
- iPXE 获取约 52 MiB 的 `Image`；
- iPXE 获取约 41 MiB 的 `initrd`；
- initrd 的 Wget 完整获取 4,211,388,416 字节 ISO。

所以本环境最终链路是：

```text
Thor UEFI → ARM64 iPXE（TFTP）→ NVIDIA Image/initrd（HTTP）→ 完整 ISO（HTTP）
```

### 编译 ARM64 iPXE

源码取自官方 iPXE 仓库：

```bash
git clone --depth 1 https://github.com/ipxe/ipxe.git
```

本次构建所用提交：

```text
21f9cda4d5fdaa3ccb211bdc1e19ecad391fd6af
```

在 Ubuntu x86_64 主机上可以安装 ARM64 交叉编译器：

```bash
sudo apt update
sudo apt install -y make gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu \
  liblzma-dev
```

然后将菜单嵌入 SNP-only EFI：

```bash
cd ipxe/src
make -j"$(nproc)" bin-arm64-efi/snponly.efi \
  CROSS=aarch64-linux-gnu- \
  EMBED=/home/javen03/data/PXE/thor-ipxe/thor.ipxe

sudo install -m 0644 bin-arm64-efi/snponly.efi \
  /home/javen03/data/netboot/tftp/efi/thor-ipxeaa64.efi
```

本机实际使用已有的 OpenWrt AArch64 工具链，构建脚本位于：

```text
/home/javen03/data/PXE/thor-ipxe/build.sh
```

构建产物 SHA256：

```text
41195d8b30c8cba5ba9511372c4529dce505e7d9529ab8378f63bf242cd6ed88
```

该 iPXE 文件没有签名，Thor 的 Secure Boot 必须关闭。若生产环境要求 Secure Boot，应建立自己的 UEFI 签名和信任链，不能直接照搬未签名文件。

## 六、iPXE 菜单

菜单源文件是：

```text
/home/javen03/data/PXE/thor-ipxe/thor.ipxe
```

核心配置如下。启动参数来自 NVIDIA ISO 自带的 `boot/grub/grub.cfg`，不要擅自删除 Thor 的板级参数：

```ipxe
#!ipxe
set base http://192.168.10.220:8088/thor
set net boot=casper ip=dhcp url=${base}/jetsoninstaller.iso

:dhcp
dhcp && goto menu
sleep 2
goto dhcp

:menu
menu Jetson AGX Thor - JetPack 7.0 / r38.2 / Ubuntu 24.04 / 6.8.12-tegra
item rescue  Rescue shell (safe, does not install)
item install !! INSTALL JetPack 7.0 - ERASES /dev/nvme0n1
item reboot  Reboot
item exit    Return to firmware boot menu
choose --default rescue target || goto menu
goto ${target}

:rescue
kernel ${base}/Image initrd=initrd \
  autoinstall fsck.mode=skip boot-live-env systemd.unit=rescue.target \
  force-platform=jetsoniso_thor ... ${net}
initrd --name initrd ${base}/initrd
boot

:install
echo WARNING: this erases /dev/nvme0n1
echo -n Type INSTALL to continue:
read confirm
iseq ${confirm} INSTALL || goto menu
kernel ${base}/Image initrd=initrd \
  autoinstall fsck.mode=skip force-platform=jetsoniso_thor \
  force-bootdisk=nvme0n1 ... ${net}
initrd --name initrd ${base}/initrd
boot
```

省略号位置必须替换为镜像原始的完整参数。当前项目中的 `make-script.py` 会自动从 `original-grub.cfg` 提取 NVMe 安装和 rescue 参数，并修正原 rescue 项中 `jetoniso_thor` 的拼写，因此更新镜像时应重新生成菜单，不能复制旧版本参数。

安装项包含：

```text
autoinstall force-bootdisk=nvme0n1
```

选择后会覆盖 `/dev/nvme0n1`，后面不能假设安装器还会再次询问。菜单要求现场输入大写 `INSTALL`，输入其他内容返回菜单；默认光标放在安全的 rescue 项，并且没有自动安装倒计时。

## 七、配置本机 TFTP 和 HTTP

本机 TFTP 使用 dnsmasq，但不提供 DHCP：

```ini
port=0
interface=enp4s0
bind-interfaces
enable-tftp=enp4s0
tftp-root=/home/javen03/data/netboot/tftp
tftp-port-range=40000,40031
log-facility=-
```

HTTP 使用 nginx，监听 `192.168.10.220:8088`，根目录为：

```text
/home/javen03/data/netboot/http
```

已有配置中的普通静态文件规则即可提供 `/thor/`，不需要为 Thor 单独增加 location：

```nginx
server {
    listen 192.168.10.220:8088;
    root /home/javen03/data/netboot/http;
    autoindex off;

    location / {
        try_files $uri $uri/ =404;
    }
}
```

启动并设置开机自启：

```bash
sudo systemctl enable --now netboot-tftp netboot-http
systemctl is-active netboot-tftp netboot-http
```

## 八、在主路由 dnsmasq 中增加 ARM64 分流

主路由地址是 `192.168.10.1`，PXE 服务器是 `192.168.10.220`。在已有 `/etc/dnsmasq.conf` 后追加：

```ini
# BEGIN NETBOOT THOR ARM64
dhcp-match=set:netboot_efiarm64,option:client-arch,11
dhcp-boot=tag:netboot_pxe,tag:!netboot_ipxe,tag:netboot_efiarm64,efi/thor-ipxeaa64.efi,,192.168.10.220
# END NETBOOT THOR ARM64
```

完整分流关系是：

| 客户端 | DHCP option 93 | 首阶段文件 |
|---|---:|---|
| Legacy BIOS x86 | 0 | `undionly.kpxe` |
| UEFI x64 | 7/9 | `ipxe.efi` |
| UEFI ARM64 / Thor | 11 | `efi/thor-ipxeaa64.efi` |
| 已进入 iPXE | user-class `iPXE` | 保留原环境的 HTTP 菜单规则 |

修改前备份，检查语法再重启：

```sh
cp /etc/dnsmasq.conf /etc/dnsmasq.conf.bak.$(date +%Y%m%d-%H%M%S)
dnsmasq --test
/etc/init.d/dnsmasq restart
```

OpenWrt 的运行配置可能位于 `/var/etc/dnsmasq.conf.*`，它通常会通过 `conf-file` 引入 `/etc/dnsmasq.conf`。不要因为运行文件里搜不到 ARM64 行就重复追加；应同时检查进程参数、包含关系和 `dnsmasq --test`。

## 九、设备端启动与安装

1. 关闭 Secure Boot。
2. 网线接入 PXE 局域网。
3. 开机连续按 `Esc` 进入 UEFI。
4. 进入 Boot Manager，选择有线网卡对应的 `UEFI PXEv4`。
5. 看到 iPXE 菜单后，先选 `Rescue shell` 验证硬件和网络。
6. 确认 `/dev/nvme0n1` 可以清空后，选择安装项并输入大写 `INSTALL`。
7. 等待 initrd 下载完整 ISO。局域网吞吐和磁盘速度会直接影响等待时间。
8. 安装完成后从 NVMe 启动，完成 NVIDIA OOBE 初始设置。

如果 UEFI 固件版本与 r38.2 ISO 不匹配，可能出现启动或显示异常。先记录开机 NVIDIA 画面显示的 UEFI 版本，再按官方兼容说明调整显示交接设置；不要为了黑屏直接盲目回刷固件。

## 十、验证命令

### 服务器端

```bash
systemctl is-active netboot-http netboot-tftp

curl -fI http://192.168.10.220:8088/thor/Image
curl -fI http://192.168.10.220:8088/thor/initrd
curl -fI http://192.168.10.220:8088/thor/jetsoninstaller.iso

curl --max-time 30 -o /tmp/thor-ipxeaa64.efi \
  tftp://192.168.10.220/efi/thor-ipxeaa64.efi

sha256sum /tmp/thor-ipxeaa64.efi
sudo journalctl -u netboot-tftp --since '10 minutes ago'
sudo tail -f /var/log/netboot/access.log
```

正确的 HTTP 响应应包含：

```text
/thor/Image               52,251,136 bytes
/thor/initrd              41,982,165 bytes
/thor/jetsoninstaller.iso 4,211,388,416 bytes
```

### 路由器端

```sh
dnsmasq --test
grep -n -E 'efiarm64|thor-ipxe|client-arch,11' /etc/dnsmasq.conf
logread -f | grep -E 'DHCP|PXE|thor'
```

### 安装后的 Thor

```bash
uname -a
cat /etc/os-release
cat /etc/nv_tegra_release
nvidia-smi
```

只有这些目标机输出正常，才能说明“系统已经成功安装”；服务器文件可访问只能证明 PXE 资源端正常。

## 十一、常见故障

### 1. 一直停在 `Start PXE over IPv4`

检查 DHCP 报文中是否有：

```text
option 93 = 11
next-server = 192.168.10.220
filename = efi/thor-ipxeaa64.efi
```

常见原因是只给 x64 的架构 7 配了文件，没有给 ARM64 的架构 11 配置。

### 2. TFTP 传输出现 `User aborted the transfer`

UEFI 客户端可能先中止一次再重试。若下一行出现 `sent ... thor-ipxeaa64.efi`，并且随后进入 iPXE，单次 aborted 不代表最终失败。

### 3. 日志提示 `autoexec.ipxe not found`

iPXE 会探测可选的 `autoexec.ipxe`。本环境的菜单已经嵌入 EFI 文件；菜单正常出现时，这两条 not found 可以忽略。若菜单没有出现，应确认编译时确实使用了 `EMBED=thor.ipxe`，并用 `strings` 检查二进制：

```bash
strings thor-ipxeaa64.efi | grep 'Jetson AGX Thor - JetPack 7.0'
```

### 4. 进入 `grub>`，但没有菜单

这通常说明路由器仍在分发旧的 `grubnetaa64.efi.signed` 或 `thor-grubaa64.efi`。检查当前 boot filename，应改成：

```text
efi/thor-ipxeaa64.efi
```

### 5. iPXE 出现 `Security Violation`

当前 ARM64 iPXE 未签名，需要关闭 Secure Boot。若必须开启 Secure Boot，需要自建并导入可信 UEFI 证书，再给 EFI 文件签名。

### 6. 内核和 initrd 下载成功，ISO 下载失败

内核阶段和 initrd 阶段不是同一个网络环境。检查：

- 内核命令行是否同时有 `boot=casper ip=dhcp url=...iso`；
- `url` 是否指向完整 ISO，而不是目录；
- initrd 内是否有对应网卡驱动；
- nginx access log 是否出现 User-Agent `Wget`；
- ISO 是否返回 200，Content-Length 是否完整。

### 7. 安装后黑屏或显示异常

核对 Thor UEFI 版本和 r38.2 ISO 的兼容性，按 NVIDIA 官方说明检查 `SOC Display Hand-Off Mode` 等选项。PXE 能下载内核并不代表显示交接配置一定匹配。

## 十二、这套配置的 Review 结果

截至 2026-12-01，本机和路由器的实际检查结果如下：

- `netboot-http`、`netboot-tftp` 均为 active；
- 三个 Thor HTTP 资源均返回 `200 OK`，支持 Range 请求；
- ISO SHA256 与 `SHA256SUMS` 一致；
- `Image` 确认为 ARM64，内核 `6.8.12-tegra`；
- TFTP 下载的 `thor-ipxeaa64.efi` 与构建产物 SHA256 完全一致；
- 路由器 `/etc/dnsmasq.conf` 已匹配 `client-arch,11`，指向 `efi/thor-ipxeaa64.efi`；
- 路由器 `dnsmasq --test` 通过，原 BIOS/x64 PXE 规则仍然保留；
- 实机日志证明 iPXE 已完整下载 Image/initrd，initrd 已两次完整下载 4,211,388,416 字节 ISO。

还有两个维护注意点：

1. 当前 TFTP 的 `thor-ipxeaa64.efi` 是指向项目目录构建产物的符号链接。它现在可读且已验证工作，但长期运行建议复制成普通文件，避免项目目录移动或权限变化导致 TFTP 突然失效。
2. 当前 rescue 参数仍保留 NVIDIA 原菜单里的 `autoinstall`，同时指定 `boot-live-env systemd.unit=rescue.target`。实测前应把 rescue 当作维护入口，不应假设它等同于普通 Ubuntu Live 桌面；真正安装仍只从明确标记的安装项进入。

## 十三、回滚

从路由器删除以下两行后检查语法并重启 dnsmasq：

```ini
dhcp-match=set:netboot_efiarm64,option:client-arch,11
dhcp-boot=tag:netboot_pxe,tag:!netboot_ipxe,tag:netboot_efiarm64,efi/thor-ipxeaa64.efi,,192.168.10.220
```

这样只撤销 Thor ARM64 分流，不影响原有 Windows、PE、Ubuntu x64 PXE。确认没有 Thor 正在启动后，再按需移除 `http/thor/`、TFTP ARM64 EFI 和官方 ISO。

---

这次部署最容易误判的地方，是把“ARM64”当成一种统一平台。PXE 第一阶段只解决怎样把启动程序送进机器；真正能否安装，还取决于厂商内核、固件、设备树、安装器参数和目标存储。对 Jetson Thor 来说，保留 NVIDIA 官方 ISO 的板级启动参数，比单纯找到一个 ARM64 Ubuntu 镜像更重要。
