"""The PC that reports its own problems: a small RMM agent for the lab VM.

Every minute it checks DNS, the Print Spooler, Remote Desktop, a process stuck at high
CPU, and repeated failed sign-ins. A problem must show up twice in a row before it
counts, so a short blip opens nothing. Then it opens one GLPI ticket with the right
category, a diagnostics report and the matching KB article.

Repeated failed sign-ins (Windows event 4625) open a high-priority ticket marked for
SOC escalation, mapped to MITRE ATT&CK T1110 (Brute Force).

If GLPI can't be reached, the ticket waits in a queue and is sent when the connection
is back. It never opens a second ticket for a problem that already has an open one.

Runs in the VM as SYSTEM (it needs that to read the Security log). Needs only Python.
Its GLPI tokens are in monitor.env next to it, readable only by SYSTEM and Administrators.

Usage: python pc_monitor.py [--once]
"""
import argparse
import html
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import collect_diagnostics as diag

HOME = Path(__file__).resolve().parent
CHECK_EVERY = 60  # seconds
STRIKES_NEEDED = 2  # seen twice in a row before it counts

CPU_LIMIT = 80  # % of one core, for one process, over the whole sample
CPU_SAMPLE = 5  # seconds
# Busy for a few minutes after a restore, and they finish on their own (see KB-005)
CPU_IGNORE = {"System Idle Process", "MsMpEng.exe", "MpSigStub.exe", "TiWorker.exe", "TrustedInstaller.exe"}

FAILED_SIGNINS = 5  # for one account...
FAILED_WINDOW = 10  # ...within this many minutes

# GLPI IDs set up in Phase 3. set_up_monitor.py checks they still match.
CATEGORY = {"Network": 6, "Account/Access": 7, "Hardware/Peripherals": 8, "Performance": 9}
KB = {"KB-001": 1, "KB-002": 2, "KB-003": 4, "KB-004": 5, "KB-005": 6}
URGENCY = {"medium": 3, "very high": 5}
OPEN_STATUSES = {1, 2, 3, 4}  # new, assigned, planned, waiting. 5 = solved, 6 = closed


@dataclass
class Problem:
    key: str  # one open ticket per key
    title: str
    category: str
    kb: str
    details: str
    soc: bool = False
    newest: str = ""  # time of the newest event behind it, for problems made of events


@dataclass
class State:
    """Saved between runs, so a restart doesn't forget open tickets or the queue."""
    strikes: dict = field(default_factory=dict)  # key -> times seen in a row
    first_seen: dict = field(default_factory=dict)  # key -> when it was first seen
    open_tickets: dict = field(default_factory=dict)  # key -> GLPI ticket ID
    queue: list = field(default_factory=list)  # tickets waiting for GLPI
    reported_until: dict = field(default_factory=dict)  # key -> newest event already in a ticket

    @classmethod
    def load(cls, path: Path) -> "State":
        try:
            return cls(**json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Path) -> None:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        temporary.replace(path)  # never leave a half-written file


# --- Checks. Each returns a Problem, or None when that part of the PC is healthy ---

def check_dns(state: State | None = None) -> Problem | None:
    gateway = diag.parse_gateway(diag.run("route", "print", "-4", "0.0.0.0"))
    if not gateway or not diag.ping(gateway):
        return None  # the whole network is down, which is a different problem
    if diag.dns_works("example.com"):
        return None
    servers = diag.run("powershell", "-NoProfile", "-Command",
                       "(Get-DnsClientServerAddress -AddressFamily IPv4 | "
                       "Where-Object ServerAddresses).ServerAddresses -join ', '").strip()
    return Problem("dns", "Websites won't load: DNS lookups fail", "Network", "KB-001",
                   f"The gateway ({gateway}) answers, but looking up example.com fails.\n"
                   f"DNS servers set on this PC: {servers or 'none'}")


def check_spooler(state: State | None = None) -> Problem | None:
    state = re.search(r"STATE\s+:\s+\d+\s+(\w+)", diag.run("sc", "query", "Spooler"))
    if state and state.group(1) == "RUNNING":
        return None
    start = diag.read_registry(rf"{diag.SERVICE_KEY}\Spooler", "Start")
    return Problem("spooler", "Can't print: the Print Spooler service is stopped", "Hardware/Peripherals", "KB-003",
                   f"Print Spooler: {state.group(1) if state else 'NOT FOUND'}, "
                   f"startup type {diag.START_TYPES.get(start, start)}")


def remote_desktop_faults() -> list[str]:
    faults = []
    if diag.read_registry(diag.TERMINAL_SERVER_KEY, "fDenyTSConnections"):
        faults.append("Remote Desktop is turned off")
    if "RUNNING" not in diag.run("sc", "query", "TermService"):
        faults.append("The Remote Desktop service (TermService) is not running")
    with diag.winreg.OpenKey(diag.winreg.HKEY_LOCAL_MACHINE, diag.FIREWALL_KEY) as key:
        for index in range(diag.winreg.QueryInfoKey(key)[1]):
            name, text, _ = diag.winreg.EnumValue(key, index)
            if name.startswith("RemoteDesktop-") and not name.endswith("-WSS"):
                if diag.parse_firewall_rule(text).get("Active") != "TRUE":
                    faults.append(f"Firewall rule disabled: {name}")
    return faults


def check_remote_desktop(state: State | None = None) -> Problem | None:
    faults = remote_desktop_faults()
    if not faults:
        return None
    return Problem("rdp", "IT can't connect with Remote Desktop", "Network", "KB-002", "\n".join(faults))


def busiest_process(before: dict, after: dict, seconds: float, ignore_pid: int) -> tuple[float, int, str] | None:
    """Return (% of one core, PID, name) for the busiest process between two readings."""
    usage = [((used - before[pid][1]) / seconds * 100, pid, name)
             for pid, (name, used) in after.items()
             if pid in before and pid != ignore_pid and name not in CPU_IGNORE]
    return max(usage, default=None)


def check_cpu(state: State | None = None) -> Problem | None:
    before, started = diag.cpu_seconds(), time.perf_counter()
    time.sleep(CPU_SAMPLE)
    after = diag.cpu_seconds()
    busiest = busiest_process(before, after, time.perf_counter() - started, diag.os.getpid())
    if not busiest or busiest[0] < CPU_LIMIT:
        return None
    percent, pid, name = busiest
    return Problem("cpu", "PC is very slow: a process is using a whole CPU core", "Performance", "KB-005",
                   f"{name} (PID {pid}) used {percent:.0f}% of one CPU core for {CPU_SAMPLE} seconds.\n"
                   "Check its command line before ending it. If nobody knows what it is, escalate to the SOC.")


EVENT = "{http://schemas.microsoft.com/win/2004/08/events/event}"


def parse_failed_signins(events_xml: str) -> list[dict]:
    """Read event 4625 entries from 'wevtutil qe ... /f:xml /e:Events' output."""
    signins = []
    for event in ET.fromstring(events_xml or "<Events/>").iter(f"{EVENT}Event"):
        data = {item.get("Name"): (item.text or "") for item in event.iter(f"{EVENT}Data")}
        created = event.find(f"{EVENT}System/{EVENT}TimeCreated")
        signins.append({"user": data.get("TargetUserName", "?"), "source": data.get("IpAddress", "-"),
                        "logon_type": data.get("LogonType", "?"),
                        "time": created.get("SystemTime", "")[:19] if created is not None else ""})
    return signins


def brute_force(signins: list[dict], since: str = "") -> Problem | None:
    """Count failed sign-ins per account, leaving out the ones already reported."""
    counts: dict[str, list[dict]] = {}
    for signin in (s for s in signins if s["time"] > since):
        counts.setdefault(signin["user"].lower(), []).append(signin)
    user, tries = max(counts.items(), key=lambda item: len(item[1]), default=(None, []))
    if len(tries) < FAILED_SIGNINS:
        return None
    sources = sorted({t["source"] for t in tries})
    lines = [f"{len(tries)} failed sign-ins for '{tries[0]['user']}' in the last {FAILED_WINDOW} minutes "
             f"(Windows event 4625). Limit: {FAILED_SIGNINS}.",
             f"From: {', '.join(sources)}",
             "MITRE ATT&CK: T1110 Brute Force",
             "Level 1: don't unlock or reset the account yet. Call the user back on a known number to ask if "
             "it was them, and hand this ticket to the SOC.",
             "", "Time (UTC)           Source          Logon type"]
    lines += [f"{t['time']:20} {t['source']:15} {t['logon_type']}" for t in tries[:10]]
    return Problem("brute-force", f"[SOC] Possible brute force: {len(tries)} failed sign-ins for {tries[0]['user']}",
                   "Account/Access", "KB-004", "\n".join(lines), soc=True,
                   newest=max(t["time"] for t in tries))


def check_failed_signins(state: State | None = None) -> Problem | None:
    query = (f"*[System[(EventID=4625) and TimeCreated[timediff(@SystemTime) <= {FAILED_WINDOW * 60000}]]]")
    output = diag.run("wevtutil", "qe", "Security", f"/q:{query}", "/f:xml", "/e:Events")
    if "<Events" not in output:
        raise RuntimeError(f"Can't read the Security log (run as SYSTEM or admin): {output.strip()[:200]}")
    return brute_force(parse_failed_signins(output), (state.reported_until if state else {}).get("brute-force", ""))


CHECKS = [check_dns, check_spooler, check_remote_desktop, check_cpu, check_failed_signins]


# --- GLPI ---

class Glpi:
    """Talks to GLPI's REST API with the monitor's own tokens."""

    def __init__(self, url: str, app_token: str, user_token: str):
        self.url, self.headers = url.rstrip("/"), {"Content-Type": "application/json", "App-Token": app_token}
        self.user_token = user_token

    def call(self, method: str, path: str, data: dict | None = None):
        request = urllib.request.Request(f"{self.url}/{path}", method=method, headers=self.headers,
                                         data=json.dumps({"input": data}).encode() if data is not None else None)
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
        return json.loads(body) if body else None

    def __enter__(self):
        self.headers["Authorization"] = f"user_token {self.user_token}"
        self.headers["Session-Token"] = self.call("GET", "initSession")["session_token"]
        del self.headers["Authorization"]
        self.user_id = self.call("GET", "getFullSession")["session"]["glpiID"]
        return self

    def __exit__(self, *_):
        try:
            self.call("GET", "killSession")
        except (OSError, ValueError):
            pass

    def open_ticket(self, ticket: dict) -> int:
        # The API doesn't add the account as the requester by itself, and the ticket rules need it
        return self.call("POST", "Ticket", ticket | {"_users_id_requester": self.user_id})["id"]

    def is_open(self, ticket_id: int) -> bool:
        try:
            return self.call("GET", f"Ticket/{ticket_id}")["status"] in OPEN_STATUSES
        except urllib.error.HTTPError as error:
            if error.code in (400, 404):  # deleted, or not ours to see any more
                return False
            raise


def load_settings(path: Path) -> dict[str, str]:
    settings = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            name, value = line.split("=", 1)
            settings[name.strip()] = value.strip()
    return settings


# --- Putting it together ---

# netsh hung for 60 seconds as SYSTEM on 2026-12-17 and held up a ticket. ipconfig /all shows the same adapters.
REPORT_SKIP = {"Network adapters"}


def diagnostics_report() -> str:
    parts, started = [], time.monotonic()
    for title, collect in diag.SECTIONS.items():
        if title in REPORT_SKIP:
            continue
        try:
            text = collect()
        except Exception as error:  # one broken section must not stop the ticket
            text = f"ERROR: {type(error).__name__}: {error}"
        parts.append(f"===== {title} =====\n{text.strip()}")
    parts.append(f"(Report took {time.monotonic() - started:.0f} seconds)")
    return "\n\n".join(parts)


def build_ticket(problem: Problem, first_seen: str, pc_name: str, glpi_web: str, report: str) -> dict:
    kb_link = f"{glpi_web}/front/knowbaseitem.form.php?id={KB[problem.kb]}"
    escalate = ("<p><b>Security: escalate to the SOC.</b> Mapped to MITRE ATT&amp;CK T1110 (Brute Force).</p>"
                if problem.soc else "")
    content = (f"<p>Opened automatically by the PC monitor on {html.escape(pc_name)}.</p>{escalate}"
               f"<p>First seen: {first_seen}. Confirmed: {datetime.now():%Y-%m-%d %H:%M:%S} "
               f"(it must fail {STRIKES_NEEDED} checks in a row).</p>"
               f"<pre>{html.escape(problem.details)}</pre>"
               f"<p>How to fix it: <a href=\"{kb_link}\">{problem.kb}</a></p>"
               f"<p>Diagnostics report:</p><pre>{html.escape(report)}</pre>")
    return {"name": f"{problem.title} ({pc_name})", "content": content, "type": 1,
            "itilcategories_id": CATEGORY[problem.category],
            "urgency": URGENCY["very high" if problem.soc else "medium"], "_problem": problem.key}


class Monitor:
    def __init__(self, checks, glpi_factory, state: State, log, report=diagnostics_report,
                 pc_name: str = diag.platform.node(), glpi_web: str = "http://localhost:8080"):
        self.checks, self.glpi_factory, self.state, self.log = checks, glpi_factory, state, log
        self.report, self.pc_name, self.glpi_web = report, pc_name, glpi_web

    def look(self) -> list[Problem]:
        problems = []
        for check in self.checks:
            try:
                problem = check(self.state)
            except Exception as error:  # a broken check is logged, and the others still run
                self.log(f"check {check.__name__} failed: {type(error).__name__}: {error}")
                continue
            if problem:
                problems.append(problem)
        return problems

    def update_strikes(self, problems: list[Problem]) -> list[Problem]:
        """Count how many checks in a row saw each problem. Returns the confirmed ones."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        seen = {problem.key for problem in problems}
        for key in list(self.state.strikes):
            if key not in seen:
                del self.state.strikes[key]
                self.state.first_seen.pop(key, None)
        for problem in problems:
            self.state.strikes[problem.key] = self.state.strikes.get(problem.key, 0) + 1
            self.state.first_seen.setdefault(problem.key, now)
        return [p for p in problems if self.state.strikes[p.key] >= STRIKES_NEEDED]

    def round(self) -> None:
        confirmed = self.update_strikes(self.look())
        waiting = {ticket["_problem"] for ticket in self.state.queue}
        for problem in confirmed:
            if problem.key in self.state.open_tickets or problem.key in waiting:
                continue  # one ticket per problem
            ticket = build_ticket(problem, self.state.first_seen[problem.key], self.pc_name, self.glpi_web,
                                  self.report())
            self.state.queue.append(ticket)
            if problem.newest:
                self.state.reported_until[problem.key] = problem.newest
            self.log(f"confirmed {problem.key}: {problem.title}")
        self.talk_to_glpi()

    def talk_to_glpi(self) -> None:
        if not self.state.queue and not self.state.open_tickets:
            return
        try:
            with self.glpi_factory() as glpi:
                # Forget tickets someone has solved, so the problem can be reported again if it comes back
                for key, ticket_id in list(self.state.open_tickets.items()):
                    if not glpi.is_open(ticket_id):
                        del self.state.open_tickets[key]
                        self.log(f"ticket {ticket_id} ({key}) is solved or closed")
                while self.state.queue:
                    ticket = self.state.queue[0]
                    fields = {k: v for k, v in ticket.items() if not k.startswith("_")}
                    ticket_id = glpi.open_ticket(fields)
                    self.state.open_tickets[ticket["_problem"]] = ticket_id
                    self.state.queue.pop(0)
                    self.log(f"opened ticket {ticket_id} for {ticket['_problem']}")
        except (OSError, ValueError, KeyError) as error:  # GLPI or the network is down: keep the queue
            self.log(f"GLPI not reachable, {len(self.state.queue)} ticket(s) waiting: {type(error).__name__}: {error}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Watch this PC and open GLPI tickets by itself")
    parser.add_argument("--once", action="store_true", help="run one round of checks and stop")
    parser.add_argument("--folder", type=Path, default=HOME, help="where monitor.env, state and log live")
    args = parser.parse_args()

    settings = load_settings(args.folder / "monitor.env")
    state_file, log_file = args.folder / "state.json", args.folder / "monitor.log"

    def log(text: str) -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}"
        print(line)
        with open(log_file, "a", encoding="utf-8") as file:
            file.write(line + "\n")

    state = State.load(state_file)
    monitor = Monitor(CHECKS, lambda: Glpi(settings["GLPI_API_URL"], settings["GLPI_APP_TOKEN"],
                                           settings["GLPI_USER_TOKEN"]),
                      state, log, glpi_web=settings.get("GLPI_WEB_URL", "http://localhost:8080"))
    log("monitor started")
    try:  # prove the tokens and the network work now, not when the first problem happens
        with monitor.glpi_factory() as glpi:
            log(f"GLPI reachable, signed in as user {glpi.user_id}")
    except (OSError, ValueError, KeyError) as error:
        log(f"GLPI not reachable at start: {type(error).__name__}: {error}")
    while True:
        started = time.monotonic()
        monitor.round()
        state.save(state_file)
        if args.once:
            return 0
        time.sleep(max(1, CHECK_EVERY - (time.monotonic() - started)))


if __name__ == "__main__":
    sys.exit(main())
