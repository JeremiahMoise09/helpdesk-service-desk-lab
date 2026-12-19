"""Export the practice tickets from GLPI to a CSV file, for ticket_metrics.py.

It does the same as Assistance > Tickets > Export > CSV (all pages) in GLPI, with the
columns below. It runs GLPI's own export code inside the glpi-app container, as the
technician account, so the file looks exactly like one saved from the web page.
Tickets 1 and 2 are left out: they were setup tests in Phase 3, not practice tickets.
Tickets in the trash are left out too, like in GLPI's normal ticket list, and so are the
tickets the pc-monitor account opened in Phase 7 (those are in docs/time-to-ticket.md).

Usage:
    uv run scripts/export_tickets.py docs/tickets/tickets-export.csv
"""
import argparse
import subprocess
import sys
from pathlib import Path

FIRST_PRACTICE_TICKET = 3
MONITOR_ACCOUNT = "pc-monitor"  # GLPI search option 4 is the requester
# GLPI search option IDs: ID, Title, Type, Category, Priority, Status, Opening date,
# Resolution date, Closing date, Time to resolve, Time to resolve exceeded
COLUMNS = [2, 1, 14, 7, 3, 12, 15, 17, 16, 18, 82]

PHP = """<?php
chdir('/var/www/glpi'); define('GLPI_ROOT', '/var/www/glpi');
include GLPI_ROOT . '/inc/includes.php';
$auth = new Auth(); $auth->user = new User();
if (!$auth->user->getFromDBbyName('jeremiah.tech')) { fwrite(STDERR, "no jeremiah.tech account\\n"); exit(1); }
$auth->auth_succeded = true; $auth->user_present = 1; @Session::init($auth);
$monitor = new User(); $monitor_id = $monitor->getFromDBbyName('%(monitor)s') ? $monitor->getID() : 0;
$params = Search::manageParams('Ticket', [
    'criteria' => [['field' => 2, 'searchtype' => 'contains', 'value' => '>%(after)d'],
                   ['link' => 'AND', 'field' => 4, 'searchtype' => 'notequals', 'value' => $monitor_id]],
    'sort' => [2], 'order' => ['ASC'], 'display_type' => Search::CSV_OUTPUT, 'export_all' => 1, 'is_deleted' => 0,
], false);
Search::showList('Ticket', $params, [%(columns)s]);
"""


def export(container: str = "glpi-app") -> str:
    code = PHP % {"after": FIRST_PRACTICE_TICKET - 1, "monitor": MONITOR_ACCOUNT, "columns": ", ".join(map(str, COLUMNS))}
    result = subprocess.run(["docker", "exec", "-i", container, "php"], input=code,
                            capture_output=True, text=True, encoding="utf-8")
    # GLPI warns that it can't set cookies when it runs outside a web server; that's harmless
    errors = [line for line in result.stderr.splitlines() if line.strip() and "Warning" not in line]
    if result.returncode or errors or not result.stdout.strip():
        raise RuntimeError("The GLPI export failed:\n" + "\n".join(errors or [result.stderr.strip()]))
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the practice tickets from GLPI to CSV")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        csv_text = export()
    except (RuntimeError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    args.output.write_text(csv_text, encoding="utf-8", newline="")
    print(f"Saved {len(csv_text.splitlines()) - 1} tickets to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
