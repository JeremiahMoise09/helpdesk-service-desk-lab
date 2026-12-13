"""Install Windows 11 in the lab VM with no clicking (unattended setup).

VirtualBox answers the Windows setup questions: it creates the local admin account
"labadmin", names the PC USER-PC01, and installs Guest Additions. The VM needs to be
powered off with an empty disk, so this can't wipe a Windows install by mistake.

Random lab-only passwords are saved in secrets/vm-passwords.env, which git ignores.

Usage: uv run scripts/install_windows.py X:/isos/windows11-eval.iso
"""
import argparse
import re
import secrets
import sys
import tempfile
from pathlib import Path

from new_lab_vm import vbox

PASSWORD_FILE = Path(__file__).resolve().parent.parent / "secrets" / "vm-passwords.env"
LETTERS = "abcdefghjkmnpqrstuvwxyz"  # no i, l or o, which are easy to misread
EMPTY_DISK_MAX_BYTES = 100 * 1024 * 1024


def new_password() -> str:
    """A random password that is easy to type, such as Kdmw-rtyq-4827."""
    def pick(alphabet: str, count: int) -> str:
        return "".join(secrets.choice(alphabet) for _ in range(count))
    return f"{pick(LETTERS.upper(), 1)}{pick(LETTERS, 5)}-{pick(LETTERS, 6)}-{pick('23456789', 4)}"


def load_passwords(path: Path = PASSWORD_FILE) -> dict[str, str]:
    """Read the VM passwords, creating them the first time. Never overwrites the file."""
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        with open(path, "x", encoding="utf-8", newline="\n") as file:
            file.write("# Lab-only passwords for the Windows VM\n"
                       f"labadmin={new_password()}\nlabuser={new_password()}\n")
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def vm_info(name: str) -> dict[str, str]:
    """VM settings as a dictionary."""
    pairs = re.findall(r'^"?(.+?)"?="?(.*?)"?$', vbox("showvminfo", name, "--machinereadable"), re.M)
    return {key: value.replace("\\\\", "\\") for key, value in pairs}


def reason_not_to_install(info: dict[str, str], disk_bytes: int) -> str | None:
    """Installing wipes the disk, so only allow it on a VM that is off and empty."""
    if info.get("VMState") != "poweroff":
        return f"the VM is not powered off (state: {info.get('VMState')})"
    if "SnapshotName" in info:
        return "the VM has snapshots"
    if disk_bytes > EMPTY_DISK_MAX_BYTES:
        return "the VM's disk is not empty"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Install Windows 11 in the lab VM")
    parser.add_argument("iso", type=Path, help="Windows 11 Enterprise Evaluation ISO")
    parser.add_argument("--name", default="WIN11-USER01")
    parser.add_argument("--window", choices=["gui", "headless"], default="gui")
    args = parser.parse_args()
    if not args.iso.is_file():
        parser.error(f"ISO not found: {args.iso}")

    try:
        info = vm_info(args.name)
        problem = reason_not_to_install(info, Path(info["SATA-0-0"]).stat().st_size)
        if problem:
            print(f"Stopped, nothing changed: {problem}.", file=sys.stderr)
            return 1

        # VBoxManage reads the password from a file, so it never shows in the process list
        with tempfile.TemporaryDirectory() as folder:
            password_file = Path(folder) / "password.txt"
            password_file.write_text(load_passwords()["labadmin"], encoding="utf-8")
            vbox("unattended", "install", args.name, f"--iso={args.iso.resolve()}",
                 "--user=labadmin", "--full-user-name=Lab Admin",
                 f"--user-password-file={password_file}", f"--admin-password-file={password_file}",
                 "--hostname=USER-PC01.lab.local", "--locale=en_US", "--country=US",
                 "--time-zone=America/New_York", "--install-additions", f"--start-vm={args.window}")
    except (RuntimeError, OSError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"Windows setup started in {args.name}. Passwords are in {PASSWORD_FILE}")
    print("At the desktop, restart Windows once so Guest Additions starts, then run finish_windows.py.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
