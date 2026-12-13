"""Average/median time to resolve and SLA-met % from a GLPI CSV export.

Measures ticket opened -> solved. This is a lab metric, not phone handle time.
Tickets without a solve date are skipped, and the number skipped is reported.

Usage:
    uv run scripts/ticket_metrics.py docs/tickets/tickets-export.csv --markdown docs/metrics-summary.md
"""
import argparse
import csv
import sys
from datetime import date, datetime
from pathlib import Path
from statistics import mean, median


def parse_date(text: str | None) -> datetime | None:
    """Read GLPI's default date format, with or without seconds."""
    for pattern in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime((text or "").strip(), pattern)
        except ValueError:
            continue
    return None


def read_rows(path: Path) -> list[dict]:
    # utf-8-sig also handles the hidden marker some programs put at the start of a file
    with open(path, encoding="utf-8-sig", newline="") as file:
        header = file.readline()
        file.seek(0)
        # GLPI separates columns with ";" by default, but users can change it to ","
        return list(csv.DictReader(file, delimiter=";" if ";" in header else ","))


def calculate(rows: list[dict], opened: str = "Opening date", solved: str = "Resolution date",
              title: str = "Title", sla_minutes: int = 240) -> dict:
    if not rows:
        raise ValueError("The file has no tickets")
    for column in (opened, solved, title):
        if column not in rows[0]:
            raise ValueError(f"Column '{column}' not found. Available: {' | '.join(map(str, rows[0]))}")

    tickets = []
    for row in rows:
        start, end = parse_date(row[opened]), parse_date(row[solved])
        if start and end:
            tickets.append((row[title], (end - start).total_seconds() / 60))
    if not tickets:
        raise ValueError("No tickets have both dates. Check the column names and date format.")

    minutes = [value for _, value in tickets]
    met = sum(value <= sla_minutes for value in minutes)
    return {
        "tickets": tickets,
        "counted": len(tickets),
        "skipped": len(rows) - len(tickets),
        "average": round(mean(minutes), 1),
        "median": round(median(minutes), 1),
        "max": round(max(minutes), 1),
        "sla_percent": round(100 * met / len(tickets)),
    }


def to_markdown(result: dict, sla_minutes: int) -> str:
    return f"""# Lab ticket metrics ({date.today()})

Self-generated lab tickets, not production data. SLA target: {sla_minutes} minutes to resolve.

| Tickets | Avg min | Median min | Max min | SLA met |
|---|---|---|---|---|
| {result['counted']} | {result['average']:g} | {result['median']:g} | {result['max']:g} | {result['sla_percent']}% |
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Ticket metrics from a GLPI CSV export")
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--opened-column", default="Opening date")
    parser.add_argument("--solved-column", default="Resolution date")
    parser.add_argument("--title-column", default="Title")
    parser.add_argument("--sla-minutes", type=int, default=240)
    parser.add_argument("--markdown", type=Path, help="also write a summary to this file")
    args = parser.parse_args()

    try:
        result = calculate(read_rows(args.csv_path), args.opened_column, args.solved_column,
                           args.title_column, args.sla_minutes)
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    print(f"{'Minutes':>8}  {'SLA':6}  Title")
    for title, minutes in result["tickets"]:
        print(f"{minutes:8.1f}  {'met' if minutes <= args.sla_minutes else 'MISSED':6}  {title}")
    print(f"\nTickets counted: {result['counted']} (skipped, not solved: {result['skipped']})")
    print(f"Average: {result['average']:g} min | Median: {result['median']:g} min | Max: {result['max']:g} min")
    print(f"SLA met: {result['sla_percent']}% (target {args.sla_minutes} min)")

    if args.markdown:
        args.markdown.write_text(to_markdown(result, args.sla_minutes), encoding="utf-8")
        print(f"Summary saved: {args.markdown}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
