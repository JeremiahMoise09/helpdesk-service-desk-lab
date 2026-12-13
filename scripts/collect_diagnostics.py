"""First-look Level 1 diagnostic report for a Windows PC.

Read-only: it changes no settings. It checks the network in layers (gateway, internet
by IP, DNS, HTTPS), so the first FAIL points at the broken layer.
The report contains the PC name, IP addresses and user names. Read it before sharing.

Needs only Python, no extra packages. Expects an English version of Windows.
Usage: python collect_diagnostics.py [output folder]
"""
import ctypes
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import winreg
import xml.etree.ElementTree as ET
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

SERVICES = ["Spooler", "TermService", "Dnscache", "Dhcp", "wuauserv"]
START_TYPES = {2: "Automatic", 3: "Manual", 4: "Disabled"}
SERVICE_KEY = r"SYSTEM\CurrentControlSet\Services"
FIREWALL_KEY = SERVICE_KEY + r"\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
TERMINAL_SERVER_KEY = r"SYSTEM\CurrentControlSet\Control\Terminal Server"

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def run(*command: str) -> str:
    """Run a Windows command and return what it printed."""
    result = subprocess.run(command, capture_output=True, encoding="oem", errors="replace", timeout=60)
    return result.stdout + result.stderr


# --- Network layer tests, from the PC outward ---

def parse_gateway(route_output: str) -> str | None:
    """Find the default gateway in the output of 'route print -4 0.0.0.0'."""
    match = re.search(r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)", route_output, re.MULTILINE)
    return match.group(1) if match else None


def ping(address: str) -> bool:
    # ping also exits with 0 for "Destination host unreachable", so look for a real reply
    return "TTL=" in run("ping", "-n", "2", address)


def dns_works(name: str) -> bool:
    # nslookup asks the DNS server directly, so an old cached answer can't hide a fault
    return bool(re.search(rf"^Name:\s+{re.escape(name)}", run("nslookup", "-type=A", f"{name}."), re.MULTILINE))


def port_open(host: str, port: int) -> bool:
    with socket.create_connection((host, port), timeout=5):
        return True


def network_layers() -> str:
    gateway = parse_gateway(run("route", "print", "-4", "0.0.0.0"))
    tests = [
        (f"1. Default gateway ({gateway})", lambda: bool(gateway) and ping(gateway)),
        ("2. Internet by IP (8.8.8.8)", lambda: ping("8.8.8.8")),
        ("3. DNS lookup (example.com)", lambda: dns_works("example.com")),
        ("4. HTTPS port (example.com:443)", lambda: port_open("example.com", 443)),
    ]
    lines = []
    for name, test in tests:
        try:
            passed = test()
        except (OSError, subprocess.SubprocessError):
            passed = False
        lines.append(f"{'PASS' if passed else 'FAIL'}  {name}")
    return "\n".join(lines)


# --- System ---

class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in
        ("total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended")]


def system_info() -> str:
    memory = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    last_boot = datetime.now() - timedelta(milliseconds=kernel32.GetTickCount64())
    return (f"Computer:  {platform.node()}\n"
            f"Windows:   {platform.system()} {platform.release()} {platform.win32_edition()} (version {platform.version()})\n"
            f"Last boot: {last_boot:%Y-%m-%d %H:%M}\n"
            f"RAM:       {memory.free / 2**30:.1f} GB free of {memory.total / 2**30:.1f} GB")


def disk_space() -> str:
    lines = []
    for drive in os.listdrives():
        try:
            usage = shutil.disk_usage(drive)
        except OSError:
            continue  # for example, an empty DVD drive
        lines.append(f"{drive}  {usage.free / 2**30:8.1f} GB free of {usage.total / 2**30:.1f} GB")
    return "\n".join(lines)


# --- Processes ---

class ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                ("name", wintypes.WCHAR * 260)]


kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def cpu_seconds() -> dict[int, tuple[str, float]]:
    """Return {process ID: (name, CPU seconds used so far)} for every process we may read."""
    result = {}
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # 0x2 = list processes
    entry = ProcessEntry(size=ctypes.sizeof(ProcessEntry))
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        handle = kernel32.OpenProcess(0x1000, False, entry.pid)  # 0x1000 = basic info only
        if handle:
            created, ended, kernel, user = (wintypes.FILETIME() for _ in range(4))
            if kernel32.GetProcessTimes(handle, created, ended, kernel, user):
                # Windows counts in units of 100 nanoseconds
                ticks = sum((t.dwHighDateTime << 32) + t.dwLowDateTime for t in (kernel, user))
                result[entry.pid] = (entry.name, ticks / 1e7)
            kernel32.CloseHandle(handle)
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    return result


def busiest_processes(seconds: float = 2) -> str:
    # Compare two readings. Total CPU time would hide a process that only just went wrong.
    before, started = cpu_seconds(), time.perf_counter()
    time.sleep(seconds)
    after, elapsed = cpu_seconds(), time.perf_counter() - started
    usage = [((used - before[pid][1]) / elapsed * 100, pid, name)
             for pid, (name, used) in after.items()
             if pid in before and pid != os.getpid()]  # leave this script out
    lines = [f"{'CPU %':>6}  {'PID':>6}  Name"]
    lines += [f"{percent:6.0f}  {pid:6}  {name}" for percent, pid, name in sorted(usage, reverse=True)[:5]]
    return "\n".join(lines)


# --- Services, Remote Desktop, users, events ---

def read_registry(path: str, name: str):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
        return winreg.QueryValueEx(key, name)[0]


def key_services() -> str:
    lines = []
    for service in SERVICES:
        state = re.search(r"STATE\s+:\s+\d+\s+(\w+)", run("sc", "query", service))
        try:
            start = read_registry(f"{SERVICE_KEY}\\{service}", "Start")
        except OSError:
            start = None
        lines.append(f"{service:12} {state.group(1) if state else 'NOT FOUND':10} {START_TYPES.get(start, start)}")
    return "\n".join(lines)


def parse_firewall_rule(text: str) -> dict[str, str]:
    """Turn 'v2.31|Action=Allow|Active=TRUE|LPort=3389|' into a dictionary."""
    return dict(part.split("=", 1) for part in text.split("|") if "=" in part)


def remote_desktop() -> str:
    denied = read_registry(TERMINAL_SERVER_KEY, "fDenyTSConnections")
    rules = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, FIREWALL_KEY) as key:
        for index in range(winreg.QueryInfoKey(key)[1]):
            name, text, _ = winreg.EnumValue(key, index)
            # The WebSocket (WSS) rule is a separate feature that is normally off, so skip it
            if name.startswith("RemoteDesktop-") and not name.endswith("-WSS"):
                rule = parse_firewall_rule(text)
                state = "Enabled" if rule.get("Active") == "TRUE" else "DISABLED"
                rules.append(f"  {state:9} {name} (port {rule.get('LPort', 'any')})")
    return "\n".join([
        f"Remote Desktop turned on: {'No' if denied else 'Yes'}",
        "Firewall rules:",
        *(rules or ["  None found. Windows Home has none, because it can't accept Remote Desktop."]),
    ])


def parse_user_names(net_user_output: str) -> list[str]:
    """Read the names from 'net user', which prints them in columns 25 characters wide."""
    names, in_list = [], False
    for line in net_user_output.splitlines():
        if line.startswith("-----"):
            in_list = True
        elif line.startswith("The command"):
            break
        elif in_list:
            names += [line[i:i + 25].strip() for i in range(0, len(line), 25)]
    return [name for name in names if name]


def local_users() -> str:
    lines = []
    for name in parse_user_names(run("net", "user")):
        active = re.search(r"^Account active\s+(\w+)", run("net", "user", name), re.MULTILINE)
        lines.append(f"{name:22} {'enabled' if active and active.group(1) == 'Yes' else 'DISABLED'}")
    return "\n".join(lines)


def system_errors() -> str:
    query = "*[System[(Level=2) and TimeCreated[timediff(@SystemTime) <= 86400000]]]"
    output = run("wevtutil", "qe", "System", f"/q:{query}", "/c:10", "/rd:true", "/f:xml")
    space = {"e": "http://schemas.microsoft.com/win/2004/08/events/event"}
    lines = []
    for event in ET.fromstring(f"<all>{output}</all>").findall("e:Event/e:System", space):
        # Windows stores event times in UTC
        when = datetime.fromisoformat(event.find("e:TimeCreated", space).get("SystemTime")).astimezone()
        lines.append(f"{when:%Y-%m-%d %H:%M}  ID {event.findtext('e:EventID', None, space):6} "
                     f"{event.find('e:Provider', space).get('Name')}")
    return "\n".join(lines) or "None"


SECTIONS = {
    "Network layer tests (the first FAIL is where to look)": network_layers,
    "System": system_info,
    "Disk space": disk_space,
    "Busiest processes right now (% of one CPU core)": busiest_processes,
    "Network adapters": lambda: run("netsh", "interface", "show", "interface"),
    "IP configuration and DNS servers": lambda: run("ipconfig", "/all"),
    "Key services": key_services,
    "Remote Desktop": remote_desktop,
    "Local users": local_users,
    "System errors, last 24 hours (max 10)": system_errors,
}


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Desktop" / "diag"
    folder.mkdir(parents=True, exist_ok=True)
    report = folder / f"diag-{platform.node()}-{datetime.now():%Y%m%d-%H%M%S}.txt"

    with open(report, "w", encoding="utf-8") as file:
        for title, collect in SECTIONS.items():
            # One failing check goes in the report and does not stop the others
            try:
                text = collect()
            except Exception as error:
                text = f"ERROR: {type(error).__name__}: {error}"
            file.write(f"===== {title} =====\n{text.strip()}\n\n")
            if collect is network_layers:
                print(text)
    print(f"Report saved: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
