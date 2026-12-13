"""Create the Windows 11 "user PC" VM in VirtualBox, ready for Windows setup.

Builds the VM with what Windows 11 needs (EFI, TPM 2.0, Secure Boot), attaches the
ISO, and forwards 127.0.0.1:3390 on this PC to Remote Desktop in the VM.
It does not start the VM, and it stops if the VM already exists.

Usage: uv run scripts/new_lab_vm.py X:/isos/windows11-eval.iso
"""
import argparse
import subprocess
import sys
from pathlib import Path

VBOXMANAGE = Path(r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe")


def vbox(*args: object) -> str:
    """Run VBoxManage and return its output. Raises an error if it fails."""
    result = subprocess.run([str(VBOXMANAGE), *map(str, args)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"VBoxManage {args[0]} failed:\n{result.stderr.strip()}")
    return result.stdout


def create_vm(iso: Path, name: str, folder: Path, memory_mb: int, cpus: int, disk_gb: int, rdp_port: int) -> None:
    disk = folder / name / f"{name}.vdi"

    vbox("createvm", "--name", name, "--ostype", "Windows11_64", "--basefolder", folder, "--register")

    # Hardware. NAT gives the VM internet without exposing it to the home network.
    vbox("modifyvm", name, "--memory", memory_mb, "--cpus", cpus,
         "--firmware", "efi64", "--tpm-type", "2.0",
         "--graphicscontroller", "vboxsvga", "--vram", 128, "--mouse", "usbtablet", "--usb-xhci", "on",
         "--nic1", "nat", "--nat-pf1", f"rdp,tcp,127.0.0.1,{rdp_port},,3389",
         "--boot1", "dvd", "--boot2", "disk", "--boot3", "none", "--boot4", "none")

    # Secure Boot with Microsoft's keys
    vbox("modifynvram", name, "inituefivarstore")
    vbox("modifynvram", name, "enrollmssignatures")
    vbox("modifynvram", name, "enrollorclpk")
    vbox("modifynvram", name, "secureboot", "--enable")

    # The disk file starts small and grows as Windows uses it
    vbox("createmedium", "disk", "--filename", disk, "--size", disk_gb * 1024, "--variant", "Standard")
    vbox("storagectl", name, "--name", "SATA", "--add", "sata", "--controller", "IntelAhci", "--portcount", 2)
    vbox("storageattach", name, "--storagectl", "SATA", "--port", 0, "--device", 0, "--type", "hdd", "--medium", disk)
    vbox("storageattach", name, "--storagectl", "SATA", "--port", 1, "--device", 0, "--type", "dvddrive", "--medium", iso)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the Windows 11 lab VM")
    parser.add_argument("iso", type=Path, help="Windows 11 Enterprise Evaluation ISO")
    parser.add_argument("--name", default="WIN11-USER01")
    parser.add_argument("--folder", type=Path, default=Path("X:/VMs"))
    parser.add_argument("--memory-mb", type=int, default=4096)
    parser.add_argument("--cpus", type=int, default=4, help="2 can hang at boot when Hyper-V (Docker) is on")
    parser.add_argument("--disk-gb", type=int, default=64, help="Windows 11 asks for at least 64")
    parser.add_argument("--rdp-port", type=int, default=3390)
    args = parser.parse_args()

    if not VBOXMANAGE.exists():
        parser.error("VirtualBox is not installed")
    if not args.iso.is_file():
        parser.error(f"ISO not found: {args.iso}")

    try:
        if f'"{args.name}" ' in vbox("list", "vms"):
            parser.error(f"VM {args.name} already exists")
        create_vm(args.iso.resolve(), args.name, args.folder.resolve(),
                  args.memory_mb, args.cpus, args.disk_gb, args.rdp_port)
    except RuntimeError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"Created {args.name} ({args.memory_mb} MB RAM, {args.cpus} CPUs, {args.disk_gb} GB disk). Not started.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
