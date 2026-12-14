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

ADAPTER = "Ethernet"
# Addresses reserved for documentation (RFC 5737 and RFC 3849), so no real server ever answers.
# Both are needed: with only the IPv4 one, Windows could still use its IPv6 DNS server.
BAD_DNS = ["192.0.2.53", "2001:db8::53"]


@dataclass
class Fault:
    break_code: str
    undo_code: str
    healthy: list[tuple[str, str, str]]  # (what we check, PowerShell that checks it, expected answer)
    broken: list[tuple[str, str, str]]


def ping(address: str) -> str:
    return f"Test-Connection {address} -Count 2 -Quiet"


DNS_LOOKUP = "[bool](Resolve-DnsName example.com -Type A -DnsOnly -ErrorAction SilentlyContinue)"
WEBSITE = "curl.exe -s -o NUL -m 20 https://example.com; $LASTEXITCODE -eq 0"
BAD_LIST = ",".join(f"'{address}'" for address in BAD_DNS)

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
}


def run_step(guest: Guest, title: str, code: str, checks: list[tuple[str, str, str]]) -> bool:
    print(f"\n{title}")
    questions = "\n".join(f'"$({check})"' for _, check, _ in checks)
    return grade(guest.run_as_admin(f"{code}\n{questions}"), checks)


def main() -> int:
    parser = argparse.ArgumentParser(description="Break the lab VM for a practice ticket")
    parser.add_argument("ticket", choices=sorted(FAULTS))
    parser.add_argument("--name", default="WIN11-USER01")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--test", action="store_true", help="break it, check it, then undo it")
    mode.add_argument("--undo", action="store_true", help="only undo the fault")
    args = parser.parse_args()
    fault = FAULTS[args.ticket]

    try:
        with tempfile.TemporaryDirectory() as folder:
            guest = Guest(args.name, Path(folder), load_passwords()["labadmin"])
            guest.wait_until_ready()
            if args.undo:
                return 0 if run_step(guest, "After undoing the fault", fault.undo_code, fault.healthy) else 1
            if not run_step(guest, "Before: is the PC healthy?", "", fault.healthy):
                print("The PC is not healthy, so nothing was changed. Restore baseline-rdp-ready first.")
                return 1
            broken = False
            try:
                broken = run_step(guest, "After breaking it", fault.break_code, fault.broken)
            finally:
                # Never leave a half-working fault behind
                if args.test or not broken:
                    fixed = run_step(guest, "After undoing the fault", fault.undo_code, fault.healthy)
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
