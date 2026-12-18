"""Measure how long the PC monitor takes to open a ticket after something breaks.

For each fault, several times: break the VM with inject_fault.py, wait for the monitor's
ticket in GLPI, fix the VM, wait one healthy minute, then solve the ticket as jeremiah.tech
so the next run can open a new one.

Breaking the VM takes 30-60 seconds (typing into the VM, then checks), and the exact moment
it breaks isn't known. So each run is timed from both the start and the end of breaking it.
The real time-to-ticket is between the two.

Needs the monitor installed (set_up_monitor.py --vm) and labadmin signed in to the VM's window.
Read-only on GLPI's database except for solving the monitor's own tickets.

Usage: uv run scripts/measure_time_to_ticket.py [--runs 3] [--faults T-001 T-002 ...]
"""
import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import median

REPO = Path(__file__).resolve().parent.parent
RESULTS = REPO / "docs" / "time-to-ticket.csv"
SUMMARY = REPO / "docs" / "time-to-ticket.md"
FAULTS = ["T-001", "T-002", "T-003", "T-005", "BRUTE-FORCE"]
WAIT_FOR_TICKET = 8 * 60  # seconds
HEALTHY_WAIT = 75  # one monitor round after the fix, so it sees the PC healthy before the ticket closes

SOLVE = r"""<?php
chdir('/var/www/glpi'); define('GLPI_ROOT', '/var/www/glpi');
include GLPI_ROOT . '/inc/includes.php';
$in = json_decode(stream_get_contents(STDIN), true);
$auth = new Auth(); $auth->user = new User();
if (!$auth->user->getFromDBbyName('jeremiah.tech')) { fwrite(STDERR, "no jeremiah.tech\n"); exit(1); }
$auth->auth_succeded = true; $auth->user_present = 1; @Session::init($auth);
$ok = (new ITILSolution())->add(['itemtype' => 'Ticket', 'items_id' => (int)$in['id'],
    'content' => '<p>' . htmlspecialchars($in['text']) . '</p>']);
echo json_encode(['solved' => (bool)$ok]);
"""


def sql(query: str) -> list[list[str]]:
    result = subprocess.run(["docker", "exec", "-i", "glpi-db", "sh", "-c",
                             'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -uroot glpidb -N -B'],
                            input=query, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if result.returncode:
        raise RuntimeError(f"database query failed: {result.stderr.strip()}")
    return [line.split("\t") for line in result.stdout.splitlines() if line]


def monitor_id() -> int:
    return int(sql("SELECT id FROM glpi_users WHERE name = 'pc-monitor';")[0][0])


def monitor_tickets(after_id: int, open_only: bool = False) -> list[list[str]]:
    status = " AND t.status < 5" if open_only else ""
    return sql("SELECT t.id, t.name, t.date FROM glpi_tickets t JOIN glpi_tickets_users u ON u.tickets_id = t.id "
               f"AND u.type = 1 AND u.users_id = {monitor_id()} WHERE t.is_deleted = 0 AND t.id > {after_id}{status} "
               "ORDER BY t.id;")


def solve(ticket_id: int, text: str) -> None:
    script = "/tmp/measure_solve.php"
    subprocess.run(["docker", "exec", "-i", "glpi-app", "sh", "-c", f"cat > {script}"], input=SOLVE,
                   text=True, encoding="utf-8", check=True, timeout=60)
    result = subprocess.run(["docker", "exec", "-i", "glpi-app", "php", script],
                            input=json.dumps({"id": ticket_id, "text": text}),
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
    subprocess.run(["docker", "exec", "glpi-app", "rm", "-f", script], timeout=60)
    if '"solved":true' not in result.stdout:
        raise RuntimeError(f"Could not solve ticket {ticket_id}: {result.stdout} {result.stderr}")


def inject(fault: str, *flags: str) -> bool:
    result = subprocess.run([sys.executable, str(REPO / "scripts" / "inject_fault.py"), fault, *flags],
                            capture_output=True, text=True, encoding="utf-8", timeout=900)
    print("    " + "\n    ".join(line for line in result.stdout.splitlines() if line.startswith(("PASS", "FAIL"))))
    return result.returncode == 0


def last_ticket_id() -> int:
    return int(sql("SELECT IFNULL(MAX(id), 0) FROM glpi_tickets;")[0][0])


def one_run(fault: str, run: int) -> dict:
    before = last_ticket_id()
    started = datetime.now()
    if not inject(fault):
        inject(fault, "--undo")
        raise RuntimeError(f"{fault} did not break as planned")
    broken = datetime.now()
    print(f"  broken between {started:%H:%M:%S} and {broken:%H:%M:%S}, waiting for the monitor's ticket")
    deadline = time.monotonic() + WAIT_FOR_TICKET
    tickets = []
    while not tickets and time.monotonic() < deadline:
        time.sleep(10)
        tickets = monitor_tickets(before)
    print(f"  fixing {fault}")
    inject(fault, "--undo")
    time.sleep(HEALTHY_WAIT)
    row = {"fault": fault, "run": run, "break_started": f"{started:%Y-%m-%d %H:%M:%S}",
           "break_confirmed": f"{broken:%Y-%m-%d %H:%M:%S}", "ticket": "", "ticket_opened": "",
           "seconds_from_start": "", "seconds_from_confirmed": "",
           "tickets_opened": len(monitor_tickets(before))}  # counted after the fix, so duplicates show up
    if tickets:
        ticket_id, name, opened = tickets[0]
        opened_at = datetime.strptime(opened, "%Y-%m-%d %H:%M:%S")
        row |= {"ticket": ticket_id, "ticket_opened": opened,
                "seconds_from_start": round((opened_at - started).total_seconds()),
                "seconds_from_confirmed": round((opened_at - broken).total_seconds())}
        print(f"  ticket {ticket_id} \"{name}\" at {opened}: {row['seconds_from_confirmed']}-"
              f"{row['seconds_from_start']} seconds")
    else:
        print(f"  NO TICKET within {WAIT_FOR_TICKET // 60} minutes")
    # Ticket from this run, and any duplicate, are solved so the next run starts clean
    for ticket_id, _, _ in monitor_tickets(before, open_only=True):
        solve(int(ticket_id), f"Time-to-ticket measurement: {fault} run {run}. The fault was undone by script.")
    return row


def write_summary() -> None:
    """Summarize every run saved in the CSV, including earlier sessions."""
    with open(RESULTS, encoding="utf-8", newline="") as file:
        rows = [row | {key: int(row[key]) for key in ("seconds_from_start", "seconds_from_confirmed", "tickets_opened")
                       if row[key]} for row in csv.DictReader(file)]
    lines = ["# Time to ticket: the PC monitor",
             "",
             f"Measured {datetime.now():%Y-%m-%d} with `scripts/measure_time_to_ticket.py`. Raw runs: `time-to-ticket.csv`.",
             "Each time is from breaking the VM to the monitor's ticket appearing in GLPI. Breaking it takes",
             "30-60 seconds, so each run gives a range: from when breaking finished, to when it started.",
             "",
             "| Fault | Runs | Tickets per run | Fastest | Median | Slowest |",
             "|---|---|---|---|---|---|"]
    for fault in dict.fromkeys(row["fault"] for row in rows):
        mine = [row for row in rows if row["fault"] == fault]
        timed = [row for row in mine if row["ticket"]]
        counts = sorted({row["tickets_opened"] for row in mine})
        if not timed:
            lines.append(f"| {fault} | {len(mine)} | {counts} | no ticket | | |")
            continue
        low = [row["seconds_from_confirmed"] for row in timed]
        high = [row["seconds_from_start"] for row in timed]
        fmt = lambda a, b: f"{a / 60:.1f}-{b / 60:.1f} min"
        lines.append(f"| {fault} | {len(mine)} ({len(timed)} with a ticket) | {', '.join(map(str, counts))} | "
                     f"{fmt(min(low), min(high))} | {fmt(median(low), median(high))} | {fmt(max(low), max(high))} |")
    SUMMARY.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the PC monitor's time to ticket")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--first-run", type=int, default=1, help="to carry on after an interrupted measurement")
    parser.add_argument("--faults", nargs="+", default=FAULTS)
    args = parser.parse_args()

    for ticket_id, name, _ in monitor_tickets(0, open_only=True):
        print(f"Solving ticket {ticket_id} from before this measurement: {name}")
        solve(int(ticket_id), "Opened while setting up the monitor, before the measurement runs.")

    rows = []
    new_file = not RESULTS.exists()
    try:
        for run in range(args.first_run, args.runs + 1):
            for fault in args.faults:
                print(f"{fault} run {run}")
                rows.append(one_run(fault, run))
                with open(RESULTS, "a", encoding="utf-8", newline="") as file:
                    writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                    if new_file:
                        writer.writeheader()
                        new_file = False
                    writer.writerow(rows[-1])
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    finally:
        if RESULTS.exists():
            write_summary()
    print(SUMMARY.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
