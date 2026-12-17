"""Finish the lab VM after Windows is installed, then save the clean snapshot.

Run this when the VM shows the desktop with labadmin signed in. It:
  1. creates "labuser", the standard account our pretend user Maria works in
  2. turns off the automatic sign-in that unattended setup leaves on
  3. deletes the leftover setup files, because they contain the labadmin password
  4. checks the PC name, Windows edition, accounts and internet connection
With --snapshot it also shuts the VM down and takes the "clean-baseline" snapshot.

Windows gives remote commands no admin rights, even for an administrator (that is
UAC). So this opens an admin window on the VM's desktop by sending key presses, the
same way a technician would. Don't use the VM while it runs.

Usage: uv run scripts/finish_windows.py --snapshot
"""
import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from install_windows import load_passwords, vm_info
from new_lab_vm import VBOXMANAGE, vbox

SNAPSHOT = "clean-baseline"
GUEST_FOLDER = r"C:\Users\labadmin"
WINLOGON = r"HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
SETUP_LEFTOVERS = [r"C:\Windows\Panther\unattend.xml",
                   r"C:\Windows\Panther\Unattend\unattend.xml",
                   r"C:\Windows\System32\Sysprep\unattend.xml"]

# Keyboard scan codes: a key going down, then up (up = down + 0x80)
KEYS_WIN_R = "e0 5b 13 93 e0 db"
KEYS_CTRL_SHIFT_ENTER = "1d 2a 1c 9c aa 9d"  # in the Run box: run as administrator
KEYS_ALT_Y = "38 15 95 b8"                   # "Yes" on the UAC prompt
KEYS_ESC = "01 81"


def powershell_list(items: list[str]) -> str:
    return "@(" + ",".join(f"'{item}'" for item in items) + ")"


def setup_code(labuser_password: str) -> str:
    """PowerShell that changes the VM. Safe to run twice."""
    return f"""
if (-not (Get-LocalUser labuser -ErrorAction SilentlyContinue)) {{
    $password = ConvertTo-SecureString '{labuser_password}' -AsPlainText -Force
    New-LocalUser labuser -Password $password -FullName 'Maria Lopez (lab)' -PasswordNeverExpires | Out-Null
    Add-LocalGroupMember -Group Users -Member labuser
}}
Set-ItemProperty '{WINLOGON}' AutoAdminLogon '0'
Remove-ItemProperty '{WINLOGON}' DefaultPassword -ErrorAction SilentlyContinue
Remove-Item {powershell_list(SETUP_LEFTOVERS)} -Force -ErrorAction SilentlyContinue
"""


# (what we check, PowerShell that checks it, the answer we expect)
CHECKS = [
    ("Checks have admin rights",
     "([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators')",
     "True"),
    ("PC name is USER-PC01", "$env:COMPUTERNAME", "USER-PC01"),
    ("Windows 11 Enterprise Evaluation", "(Get-CimInstance Win32_OperatingSystem).Caption",
     "Microsoft Windows 11 Enterprise Evaluation"),
    ("labuser is enabled", "(Get-LocalUser labuser).Enabled", "True"),
    ("labuser is in Users", "@(Get-LocalGroupMember Users | Where-Object Name -like '*\\labuser').Count", "1"),
    ("labuser is not an administrator",
     "@(Get-LocalGroupMember Administrators | Where-Object Name -like '*\\labuser').Count", "0"),
    ("Automatic sign-in is off", f"(Get-ItemProperty '{WINLOGON}').AutoAdminLogon", "0"),
    ("No saved sign-in password", f"$null -eq (Get-ItemProperty '{WINLOGON}').DefaultPassword", "True"),
    ("Setup files with the password are gone",
     f"@({powershell_list(SETUP_LEFTOVERS)} | Where-Object {{ Test-Path $_ }}).Count", "0"),
    ("Internet works", "Test-Connection 8.8.8.8 -Count 2 -Quiet", "True"),
    ("DNS works", "[bool](Resolve-DnsName example.com -Type A -ErrorAction SilentlyContinue)", "True"),
]


def grade(answers: list[str], checks: list[tuple[str, str, str]] = CHECKS) -> bool:
    """Compare the VM's answers with the checks and print PASS or FAIL for each."""
    if len(answers) != len(checks):
        raise RuntimeError(f"Expected {len(checks)} answers from the VM, got {len(answers)}: {answers}")
    all_passed = True
    for (label, _, expected), actual in zip(checks, answers):
        passed = actual == expected
        all_passed = all_passed and passed
        print(f"{'PASS' if passed else 'FAIL'}  {label}" + ("" if passed else f" (got: {actual!r})"))
    return all_passed


def save_output(code: str, output: str) -> str:
    """PowerShell that runs the code, then saves its output lines and a final DONE to a file."""
    # @() keeps a single line as a list. Without it, "True" + "DONE" becomes "TrueDONE".
    return f"$lines = @(& {{\n{code}\n}})\n$lines + 'DONE' | Out-File '{output}' -Encoding ascii\n"


class Guest:
    """Controls the VM through VirtualBox Guest Additions, signed in as labadmin."""

    def __init__(self, vm: str, host_folder: Path, password: str):
        self.vm = vm
        self.host_folder = host_folder
        password_file = host_folder / "password.txt"
        password_file.write_text(password, encoding="utf-8")
        self.login = ["--username", "labadmin", "--passwordfile", str(password_file)]

    def cmd(self, command: str) -> tuple[int, str]:
        """Run a command without admin rights. Returns the exit code and output."""
        try:
            result = subprocess.run(
                [str(VBOXMANAGE), "guestcontrol", self.vm, *self.login, "run", "--exe", r"C:\Windows\System32\cmd.exe",
                 "--timeout", "60000", "--wait-stdout", "--wait-stderr", "--", "/c", command],
                capture_output=True, text=True, errors="replace", timeout=120)
        except subprocess.TimeoutExpired:  # seen on 2026-12-17 while a UAC prompt sat unanswered
            return 1, "VBoxManage guestcontrol did not answer in 120 seconds"
        return result.returncode, (result.stdout + result.stderr).strip()

    def wait_until_ready(self, timeout: int = 300) -> None:
        """Right after Windows starts, the VM can't run commands yet."""
        deadline = time.monotonic() + timeout
        while self.cmd("ver")[0] != 0:
            if time.monotonic() > deadline:
                raise RuntimeError("The VM is not accepting commands. Restart Windows in the VM and try again.")
            time.sleep(10)

    def copy_in(self, source: Path, target: str) -> None:
        vbox("guestcontrol", self.vm, "copyto", *self.login, f"--target-directory={target}", source)

    def copy_out(self, source: str, target: Path) -> None:
        vbox("guestcontrol", self.vm, "copyfrom", *self.login, f"--target-directory={target}", source)

    def press(self, scan_codes: str, wait: float) -> None:
        vbox("controlvm", self.vm, "keyboardputscancode", *scan_codes.split())
        time.sleep(wait)

    def start_as_admin(self, script: str, started: str, tries: int = 3) -> None:
        """Type the command into the Run box, and check that it really started.

        When the VM is slow, the Run box opens late and loses the first letters, so try again.
        """
        for attempt in range(tries):
            self.press(KEYS_WIN_R, 3 + 4 * attempt)  # give a slow VM longer each time
            vbox("controlvm", self.vm, "keyboardputstring",
                 f"powershell -NoProfile -ExecutionPolicy Bypass -File {script}")
            time.sleep(2 + 2 * attempt)
            self.press(KEYS_CTRL_SHIFT_ENTER, 8)
            self.press(KEYS_ALT_Y, 5)
            for check in range(10):
                if "STARTED" in self.cmd(f"type {started} 2>nul")[1]:
                    return
                if check in (2, 5):
                    self.press(KEYS_ALT_Y, 2)  # the UAC prompt may have opened after the first "Yes"
                time.sleep(3)
            self.press(KEYS_ESC, 2)  # close an error box or a Run box that is still open
        raise RuntimeError("The admin window did not open. Is labadmin signed in to the VM's own window?")

    def run_as_admin(self, code: str, timeout: int = 180) -> list[str]:
        """Run PowerShell in an admin window on the VM's desktop. Returns its output lines."""
        script, output = rf"{GUEST_FOLDER}\lab-setup.ps1", rf"{GUEST_FOLDER}\lab-setup.txt"
        started = rf"{GUEST_FOLDER}\lab-started.txt"
        host_script = self.host_folder / "lab-setup.ps1"
        host_script.write_text(f"'STARTED' | Out-File '{started}' -Encoding ascii\n" + save_output(code, output),
                               encoding="utf-8")
        self.cmd(f"del /q {script} {output} {started} 2>nul")
        try:
            self.copy_in(host_script, script)
            self.start_as_admin(script, started)
            deadline = time.monotonic() + timeout
            while True:
                lines = [line.strip() for line in self.cmd(f"type {output}")[1].splitlines()]
                if lines and lines[-1] == "DONE":
                    return lines[:-1]
                if time.monotonic() > deadline:
                    raise RuntimeError("The admin window did not finish. Is labadmin signed in to the VM?")
                time.sleep(5)
        finally:
            self.cmd(f"del /q {script} {output} {started} 2>nul")  # the script contains labuser's password

    def shut_down(self, timeout: int = 600) -> None:
        self.cmd("shutdown /s /t 5")
        deadline = time.monotonic() + timeout
        while vm_info(self.vm)["VMState"] != "poweroff":
            if time.monotonic() > deadline:
                raise RuntimeError("The VM did not shut down in time")
            time.sleep(5)
        time.sleep(5)  # VirtualBox needs a moment to release the VM


def clean_up_host(vm: str) -> None:
    """Empty the DVD drives and delete the generated answer files from this PC."""
    info = vm_info(vm)
    for key, medium in info.items():
        if key.startswith("SATA-") and medium.lower().endswith((".iso", ".viso")):
            _, port, device = key.split("-")
            vbox("storageattach", vm, "--storagectl", "SATA", "--port", port, "--device", device,
                 "--type", "dvddrive", "--medium", "emptydrive", "--forceunmount")
    for file in Path(info["CfgFile"]).parent.glob("Unattended-*"):
        file.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="Finish and check the Windows 11 lab VM")
    parser.add_argument("--name", default="WIN11-USER01")
    parser.add_argument("--snapshot", action="store_true", help=f"shut down and take '{SNAPSHOT}'")
    args = parser.parse_args()

    try:
        passwords = load_passwords()
        with tempfile.TemporaryDirectory() as folder:
            guest = Guest(args.name, Path(folder), passwords["labadmin"])
            guest.wait_until_ready()
            questions = "\n".join(f'"$({code})"' for _, code, _ in CHECKS)
            if not grade(guest.run_as_admin(setup_code(passwords["labuser"]) + questions)):
                print("Some checks failed, so no snapshot was taken.")
                return 1
            clean_up_host(args.name)
            if args.snapshot:
                if "SnapshotName" in vm_info(args.name):
                    raise RuntimeError("the VM already has a snapshot, so none was taken")
                guest.shut_down()
                vbox("snapshot", args.name, "take", SNAPSHOT,
                     "--description", "Fresh Windows 11 with labadmin and labuser")
                print(f"PASS  Snapshot {SNAPSHOT} taken")
    except (RuntimeError, OSError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
