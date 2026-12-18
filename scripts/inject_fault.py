"""Break the lab VM on purpose, so there is a real problem to work as a ticket.

Run this with labadmin signed in to the VM's own window (not Remote Desktop), and
don't use the VM while it runs. It checks that the PC is healthy, breaks it, then
checks that the right thing broke and nothing else did.

Usage: uv run scripts/inject_fault.py T-001          # break it and leave it broken
       uv run scripts/inject_fault.py T-001 --test   # break it, check, then undo it
       uv run scripts/inject_fault.py T-001 --undo   # only undo it
"""
import argparse
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from finish_windows import Guest, grade
from install_windows import load_passwords
from set_up_support import rdp_answers

ADAPTER = "Ethernet"
RDP_PORT = 3390  # this PC's port, which VirtualBox forwards to 3389 in the VM
# Addresses reserved for documentation (RFC 5737 and RFC 3849), so no real server ever answers.
# Both are needed: with only the IPv4 one, Windows could still use its IPv6 DNS server.
BAD_DNS = ["192.0.2.53", "2001:db8::53"]


@dataclass
class Fault:
    break_code: str
    undo_code: str
    healthy: list[tuple[str, str, str]]  # (what we check, PowerShell that checks it, expected answer)
    broken: list[tuple[str, str, str]]
    breaks_rdp: bool = False  # also test Remote Desktop from this PC, the way a technician connects


def ping(address: str) -> str:
    return f"Test-Connection {address} -Count 2 -Quiet"


DNS_LOOKUP = "[bool](Resolve-DnsName example.com -Type A -DnsOnly -ErrorAction SilentlyContinue)"
WEBSITE = "curl.exe -s -o NUL -m 20 https://example.com; $LASTEXITCODE -eq 0"
RDP_RULES_ON = "@(Get-NetFirewallRule -DisplayGroup 'Remote Desktop' | Where-Object Enabled -eq 'True').Count -gt 0"
RDP_SERVICE = "(Get-Service TermService).Status"
SPOOLER = "(Get-Service Spooler).Status"
SPOOLER_STARTUP = "(Get-Service Spooler).StartType"
PRINTERS_LISTED = "[bool](Get-Printer -ErrorAction SilentlyContinue)"
USER_ENABLED = "(Get-LocalUser labuser).Enabled"
USER_LOCKED = "(Get-CimInstance Win32_UserAccount -Filter \"Name='labuser' AND LocalAccount=True\").Lockout"
ADMIN_ENABLED = "(Get-LocalUser labadmin).Enabled"
HOG_LOOP = "while($true){ $x = 1 }"  # never stops, so it keeps one CPU core busy
HOG_COUNT = 1  # 2 froze the whole VM on 2026-12-17 (VirtualBox on Hyper-V), so keep it to 1 of 4 cores
HOGS = ("@(Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | "
        f"Where-Object CommandLine -like '*{HOG_LOOP}*')")
HOG_SECONDS = f"({HOGS}.ProcessId | ForEach-Object {{ (Get-Process -Id $_).CPU }} | Measure-Object -Sum).Sum"
HOGS_ARE_BUSY = f"$before = {HOG_SECONDS}; Start-Sleep 5; ({HOG_SECONDS} - $before) -gt 3"
BAD_LIST = ",".join(f"'{address}'" for address in BAD_DNS)
# Guessing passwords for the built-in Administrator, like an attacker would. It is disabled and
# Windows never locks it out, so no real account gets locked. Each try is Windows event 4625.
GUESSES = 6
RECENT_FAILED = ("@(Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4625; "
                 "StartTime=(Get-Date).AddMinutes(-2)} -ErrorAction SilentlyContinue).Count")
BUILTIN_ADMIN_OFF = "(Get-LocalUser Administrator).Enabled"

FAULTS = {
    "T-001": Fault(
        break_code=f"Set-DnsClientServerAddress -InterfaceAlias '{ADAPTER}' -ServerAddresses {BAD_LIST}\n"
                   "Clear-DnsClientCache",
        undo_code=f"Set-DnsClientServerAddress -InterfaceAlias '{ADAPTER}' -ResetServerAddresses\n"
                  "Clear-DnsClientCache\nStart-Sleep 5",
        healthy=[("Internet by IP works", ping("8.8.8.8"), "True"),
                 ("DNS works", DNS_LOOKUP, "True"),
                 ("Websites load", WEBSITE, "True")],
        broken=[("Gateway still works", ping("10.0.2.2"), "True"),
                ("Internet by IP still works", ping("8.8.8.8"), "True"),
                ("DNS is broken", DNS_LOOKUP, "False"),
                ("Websites don't load", WEBSITE, "False")],
    ),
    "T-002": Fault(
        break_code="Disable-NetFirewallRule -DisplayGroup 'Remote Desktop'",
        undo_code="Enable-NetFirewallRule -DisplayGroup 'Remote Desktop'",
        healthy=[("Firewall lets Remote Desktop in", RDP_RULES_ON, "True"),
                 ("Remote Desktop service is running", RDP_SERVICE, "Running"),
                 ("Websites load", WEBSITE, "True")],
        broken=[("Firewall no longer lets Remote Desktop in", RDP_RULES_ON, "False"),
                ("Remote Desktop service still runs", RDP_SERVICE, "Running"),
                ("Websites still load", WEBSITE, "True")],
        breaks_rdp=True,
    ),
    "T-003": Fault(
        # Disabled as well as stopped, so restarting the PC doesn't fix it
        break_code="Set-Service Spooler -StartupType Disabled\nStop-Service Spooler -Force",
        undo_code="Set-Service Spooler -StartupType Automatic\nStart-Service Spooler\nStart-Sleep 3",
        healthy=[("Print Spooler is running", SPOOLER, "Running"),
                 ("Print Spooler starts with Windows", SPOOLER_STARTUP, "Automatic"),
                 ("Windows can list its printers", PRINTERS_LISTED, "True"),
                 ("Websites load", WEBSITE, "True")],
        broken=[("Print Spooler is stopped", SPOOLER, "Stopped"),
                ("Print Spooler is disabled", SPOOLER_STARTUP, "Disabled"),
                ("Windows can't list its printers", PRINTERS_LISTED, "False"),
                ("Websites still load", WEBSITE, "True")],
    ),
    "T-004": Fault(
        break_code="Disable-LocalUser labuser",
        undo_code="Enable-LocalUser labuser",
        healthy=[("Maria's account is enabled", USER_ENABLED, "True"),
                 ("Maria's account is not locked", USER_LOCKED, "False"),
                 ("The admin account is enabled", ADMIN_ENABLED, "True")],
        broken=[("Maria's account is disabled", USER_ENABLED, "False"),
                ("Maria's account is still not locked", USER_LOCKED, "False"),
                ("The admin account still works", ADMIN_ENABLED, "True")],
    ),
    "BRUTE-FORCE": Fault(
        break_code=f"1..{GUESSES} | ForEach-Object {{ net use \\\\127.0.0.1\\IPC$ /user:Administrator \"wrong-$_\" 2>&1 | Out-Null }}\n"
                   "Start-Sleep 3",
        undo_code="net use * /delete /y 2>&1 | Out-Null",  # the events stay in the log; that's the point
        healthy=[("The built-in Administrator is disabled", BUILTIN_ADMIN_OFF, "False"),
                 ("Maria's account is not locked", USER_LOCKED, "False")],
        broken=[(f"At least {GUESSES} failed sign-ins in the last 2 minutes", f"{RECENT_FAILED} -ge {GUESSES}", "True"),
                ("The built-in Administrator is still disabled", BUILTIN_ADMIN_OFF, "False"),
                ("Maria's account is still not locked", USER_LOCKED, "False")],
    ),
    "T-005": Fault(
        # Restarting the PC also ends these, so don't restart it before the ticket is worked
        # Idle priority: Windows serves everything else first, but the loop still uses a whole free core.
        # At normal priority the VM froze twice on 2026-12-17 (cause not confirmed).
        break_code=f"1..{HOG_COUNT} | ForEach-Object {{ (Start-Process powershell -WindowStyle Hidden -PassThru "
                   f"-ArgumentList '-NoProfile','-Command','{HOG_LOOP}').PriorityClass = 'Idle' }}\nStart-Sleep 5",
        undo_code=f"{HOGS} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}\nStart-Sleep 2",
        healthy=[("No runaway processes", f"{HOGS}.Count", "0"),
                 ("Websites load", WEBSITE, "True")],
        broken=[(f"{HOG_COUNT} runaway processes are running", f"{HOGS}.Count", str(HOG_COUNT)),
                ("They are using a lot of CPU", HOGS_ARE_BUSY, "True"),
                ("Websites still load", WEBSITE, "True")],
    ),
}


def run_step(guest: Guest, title: str, code: str, checks: list[tuple[str, str, str]],
             rdp_expected: bool | None = None) -> bool:
    """Run code in the VM, then check the result. rdp_expected=None skips the Remote Desktop test."""
    print(f"\n{title}")
    questions = "\n".join(f'"$({check})"' for _, check, _ in checks)
    passed = grade(guest.run_as_admin(f"{code}\n{questions}"), checks)
    if rdp_expected is None:
        return passed
    as_expected = rdp_answers(RDP_PORT) == rdp_expected
    print(f"{'PASS' if as_expected else 'FAIL'}  Remote Desktop from this PC {'works' if rdp_expected else 'is blocked'}")
    return passed and as_expected


def main() -> int:
    parser = argparse.ArgumentParser(description="Break the lab VM for a practice ticket")
    parser.add_argument("ticket", choices=sorted(FAULTS))
    parser.add_argument("--name", default="WIN11-USER01")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--test", action="store_true", help="break it, check it, then undo it")
    mode.add_argument("--undo", action="store_true", help="only undo the fault")
    args = parser.parse_args()
    fault = FAULTS[args.ticket]
    rdp_healthy, rdp_broken = (True, False) if fault.breaks_rdp else (None, None)

    try:
        with tempfile.TemporaryDirectory() as folder:
            guest = Guest(args.name, Path(folder), load_passwords()["labadmin"])
            guest.wait_until_ready()
            if args.undo:
                return 0 if run_step(guest, "After undoing the fault", fault.undo_code, fault.healthy,
                                     rdp_healthy) else 1
            if not run_step(guest, "Before: is the PC healthy?", "", fault.healthy, rdp_healthy):
                print("The PC is not healthy, so nothing was changed. Restore baseline-v2 first.")
                return 1
            broken = False
            try:
                broken = run_step(guest, "After breaking it", fault.break_code, fault.broken, rdp_broken)
            finally:
                # Never leave a half-working fault behind
                if args.test or not broken:
                    fixed = run_step(guest, "After undoing the fault", fault.undo_code, fault.healthy,
                                     rdp_healthy)
    except (RuntimeError, OSError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    if args.test:
        return 0 if broken and fixed else 1
    print("\nThe PC is now broken. Open the ticket in GLPI." if broken
          else "\nThe fault did not work as planned, so it was undone.")
    return 0 if broken else 1


if __name__ == "__main__":
    sys.exit(main())
