"""Get the lab VM ready for remote support.

Run this with labadmin signed in to the VM. Don't use the VM while it runs. It:
  1. installs Python in the VM, for the diagnostics script
  2. turns on Remote Desktop, keeps Network Level Authentication on, and lets labuser connect
  3. keeps the VM's screen on, so a black screen always means a real problem
  4. copies collect_diagnostics.py to C:\\Support, runs it as administrator, and saves
     the report on this PC as the "healthy" baseline
VirtualBox only forwards Remote Desktop from 127.0.0.1:3390, so other PCs can't reach it.

Usage: uv run scripts/set_up_support.py X:/installers/python/python-3.15.3-amd64.exe
"""
import argparse
import re
import socket
import sys
import tempfile
from pathlib import Path

from finish_windows import GUEST_FOLDER, Guest, grade
from install_windows import load_passwords

REPO = Path(__file__).resolve().parent.parent
TERMINAL_SERVER = r"HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server"
PYTHON = r"C:\Program Files\Python315\python.exe"
REPORT = r"C:\Support\baseline"

SCREEN_STAYS_ON = ("[bool](powercfg /query SCHEME_CURRENT SUB_VIDEO VIDEOIDLE | "
                   "Select-String 'Current AC Power Setting Index: 0x00000000')")

SETUP = rf"""
powercfg /change monitor-timeout-ac 0
New-Item -ItemType Directory -Force C:\Support | Out-Null
Copy-Item {GUEST_FOLDER}\collect_diagnostics.py C:\Support -Force
if (-not (Test-Path '{PYTHON}')) {{
    Start-Process {GUEST_FOLDER}\python-setup.exe -Wait -ArgumentList '/quiet InstallAllUsers=1 PrependPath=1 Include_test=0'
}}
Set-ItemProperty '{TERMINAL_SERVER}' fDenyTSConnections 0
Set-ItemProperty '{TERMINAL_SERVER}\WinStations\RDP-Tcp' UserAuthentication 1
Enable-NetFirewallRule -DisplayGroup 'Remote Desktop'
if (-not (Get-LocalGroupMember 'Remote Desktop Users' | Where-Object Name -like '*\labuser')) {{
    Add-LocalGroupMember -Group 'Remote Desktop Users' -Member labuser
}}
Remove-Item {REPORT} -Recurse -Force -ErrorAction SilentlyContinue
& '{PYTHON}' C:\Support\collect_diagnostics.py {REPORT} | Out-Null
Get-ChildItem {REPORT}\diag-*.txt | Copy-Item -Destination {GUEST_FOLDER}\diag-baseline.txt -Force
"""

CHECKS = [
    ("Python runs in the VM", f"(& '{PYTHON}' -c 'print(1 + 1)')", "2"),
    ("Remote Desktop is on", f"(Get-ItemProperty '{TERMINAL_SERVER}').fDenyTSConnections", "0"),
    ("Network Level Authentication is on",
     f"(Get-ItemProperty '{TERMINAL_SERVER}\\WinStations\\RDP-Tcp').UserAuthentication", "1"),
    ("Remote Desktop service is running", "(Get-Service TermService).Status", "Running"),
    ("Remote Desktop firewall rules are all on",
     "@(Get-NetFirewallRule -DisplayGroup 'Remote Desktop' | Where-Object Enabled -ne 'True').Count", "0"),
    ("labuser may use Remote Desktop",
     "@(Get-LocalGroupMember 'Remote Desktop Users' | Where-Object Name -like '*\\labuser').Count", "1"),
    ("Screen never turns off", SCREEN_STAYS_ON, "True"),
    ("Diagnostics report was written", f"@(Get-ChildItem {REPORT}\\diag-*.txt).Count", "1"),
]


def hide_home_network(report: str) -> str:
    """Remove this home's router address and internet provider, so the report can be public."""
    report = re.sub(r"\b192\.168\.\d+\.\d+\b", "[home router]", report)
    report = re.sub(r"(DNS Suffix[ .]*:)[ \t]*\S+", r"\1 [hidden]", report)
    return "Baseline of the healthy lab VM. Home network details are hidden.\n\n" + report


def rdp_answers(port: int) -> bool:
    """Send a Remote Desktop hello. An open port isn't proof, because VirtualBox holds it open."""
    hello = bytes.fromhex("030000130ee000000000000100080003000000")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
            connection.sendall(hello)
            return connection.recv(19)[:1] == b"\x03"
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Set up Python, Remote Desktop and diagnostics in the lab VM")
    parser.add_argument("python_installer", type=Path, help="Python 3.15 64-bit installer from python.org")
    parser.add_argument("--name", default="WIN11-USER01")
    parser.add_argument("--rdp-port", type=int, default=3390)
    parser.add_argument("--report", type=Path, default=REPO / "docs" / "evidence" / "diag-baseline.txt")
    args = parser.parse_args()
    if not args.python_installer.is_file():
        parser.error(f"Installer not found: {args.python_installer}")

    try:
        with tempfile.TemporaryDirectory() as folder:
            guest = Guest(args.name, Path(folder), load_passwords()["labadmin"])
            guest.wait_until_ready()
            guest.copy_in(args.python_installer, rf"{GUEST_FOLDER}\python-setup.exe")
            guest.copy_in(REPO / "scripts" / "collect_diagnostics.py", rf"{GUEST_FOLDER}\collect_diagnostics.py")
            questions = "\n".join(f'"$({code})"' for _, code, _ in CHECKS)
            passed = grade(guest.run_as_admin(SETUP + questions, timeout=900), CHECKS)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            guest.copy_out(rf"{GUEST_FOLDER}\diag-baseline.txt", args.report)
            args.report.write_text(hide_home_network(args.report.read_text(encoding="utf-8")), encoding="utf-8")
            guest.cmd(rf"del /q {GUEST_FOLDER}\python-setup.exe {GUEST_FOLDER}\collect_diagnostics.py "
                      rf"{GUEST_FOLDER}\diag-baseline.txt")
    except (RuntimeError, OSError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    reachable = rdp_answers(args.rdp_port)
    print(f"{'PASS' if reachable else 'FAIL'}  Remote Desktop answers on 127.0.0.1:{args.rdp_port}")
    print(f"Baseline report: {args.report}")
    return 0 if passed and reachable else 1


if __name__ == "__main__":
    sys.exit(main())
