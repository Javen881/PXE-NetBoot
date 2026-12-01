#!/usr/bin/env python3
"""Deploy a reviewed Jetson AGX Thor r38.2 ISO and ARM64 iPXE binary.

This script prepares only the PXE server. It does not modify DHCP, restart
services, or flash a client disk. Run it as root against a fresh deployment.
"""
import argparse
import datetime
import hashlib
import pathlib
import shutil
import subprocess
import tempfile


EXPECTED_KERNEL = b"Linux version 6.8.12-tegra"
EXPECTED_MENU = b"Jetson AGX Thor - JetPack 7.0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", required=True, type=pathlib.Path)
    parser.add_argument("--ipxe", required=True, type=pathlib.Path,
                        help="reviewed bin-arm64-efi/snponly.efi with embedded Thor menu")
    parser.add_argument("--root", type=pathlib.Path,
                        default=pathlib.Path("/home/javen03/data/netboot"))
    args = parser.parse_args()

    if not args.iso.is_file() or not args.ipxe.is_file():
        parser.error("ISO or ARM64 iPXE binary is missing")
    if EXPECTED_MENU not in args.ipxe.read_bytes():
        parser.error("iPXE binary does not contain the reviewed Thor menu")

    iso_dest = args.root / "iso/jetsoninstaller-r38.2-arm64.iso"
    if iso_dest.exists():
        parser.error(f"refusing to overwrite existing ISO: {iso_dest}")

    with tempfile.TemporaryDirectory(prefix="thor-prepare-") as temporary:
        stage = pathlib.Path(temporary)
        subprocess.run([
            "7z", "x", "-y", f"-o{stage}", str(args.iso.resolve()),
            "casper/Image", "casper/initrd", "boot/grub/grub.cfg", "md5sum.txt",
        ], check=True)

        sums = {}
        for line in (stage / "md5sum.txt").read_text().splitlines():
            digest, name = line.split(None, 1)
            sums[name.lstrip("*").removeprefix("./")] = digest
        for name in ("casper/Image", "casper/initrd", "boot/grub/grub.cfg"):
            actual = hashlib.md5((stage / name).read_bytes()).hexdigest()
            if actual != sums.get(name):
                raise SystemExit(f"ISO internal checksum failed: {name}")

        kernel = (stage / "casper/Image").read_bytes()
        if EXPECTED_KERNEL not in kernel:
            raise SystemExit("unexpected kernel: review this ISO before deploying")
        original_cfg = (stage / "boot/grub/grub.cfg").read_text()
        if "force-platform=jetsoniso_thor" not in original_cfg:
            raise SystemExit("ISO has no reviewed Thor platform arguments")
        if "force-bootdisk=nvme0n1" not in original_cfg:
            raise SystemExit("ISO has no reviewed NVMe install target")

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = args.root / "backups" / f"thor-{stamp}"
        targets = {
            args.root / "tftp/efi/thor-ipxeaa64.efi": args.ipxe,
            args.root / "http/thor/Image": stage / "casper/Image",
            args.root / "http/thor/initrd": stage / "casper/initrd",
            args.root / "http/thor/original-grub.cfg": stage / "boot/grub/grub.cfg",
        }
        for destination, source in targets.items():
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists() or destination.is_symlink():
                saved = backup / destination.relative_to(args.root)
                saved.parent.mkdir(parents=True, exist_ok=True)
                if destination.is_symlink():
                    saved.symlink_to(destination.readlink())
                else:
                    shutil.copy2(destination, saved)
                destination.unlink()
            shutil.copyfile(source, destination)
            destination.chmod(0o644)

        iso_dest.parent.mkdir(parents=True, exist_ok=True)
        partial = iso_dest.with_suffix(".iso.part")
        shutil.copyfile(args.iso, partial)
        partial.rename(iso_dest)
        iso_dest.chmod(0o644)

        link = args.root / "http/thor/jetsoninstaller.iso"
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(iso_dest)

        with iso_dest.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        (args.root / "http/thor/SHA256SUMS").write_text(
            f"{digest}  jetsoninstaller.iso\n"
        )

    print(f"Deployed Thor resources; backup: {backup}")
    print(f"ISO SHA256: {digest}")
    print("Configure DHCP architecture 11 to efi/thor-ipxeaa64.efi")


if __name__ == "__main__":
    main()
