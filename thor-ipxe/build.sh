#!/bin/sh
# Builds thor-ipxeaa64.efi: official iPXE (git, ARM64 EFI, SNP-only) with the Thor menu embedded.
# Why: GRUB on Thor can transmit but never receives packets through the UEFI network driver,
# so GRUB cannot fetch its menu. iPXE drives the same SNP interface reliably.
# Uses the OpenWrt aarch64 cross toolchain already on this host. Needs Secure Boot off (unsigned).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
src=${IPXE_SRC:-$here/ipxe}
tc=/home/javen03/data/openwrt/2512/MX8500/MX8500/openwrt/staging_dir
[ -d "$src/.git" ] || git clone --depth 1 https://github.com/ipxe/ipxe.git "$src"
echo "iPXE commit: $(git -C "$src" rev-parse HEAD)"
python3 -I "$here/make-script.py" /home/javen03/data/netboot/http/thor/original-grub.cfg "$here/thor.ipxe"
export STAGING_DIR="$tc" PATH="$tc/toolchain-aarch64_cortex-a53_gcc-14.3.0_musl/bin:$PATH"
make -C "$src/src" -j"$(nproc)" bin-arm64-efi/snponly.efi CROSS=aarch64-openwrt-linux-musl- EMBED="$here/thor.ipxe"
install -m 644 "$src/src/bin-arm64-efi/snponly.efi" "$here/thor-ipxeaa64.efi"
echo "Built $here/thor-ipxeaa64.efi"
echo "Serve it once (needs sudo): sudo ln -sfn $here/thor-ipxeaa64.efi /home/javen03/data/netboot/tftp/efi/thor-ipxeaa64.efi"
