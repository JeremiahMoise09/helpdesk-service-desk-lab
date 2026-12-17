# Lab ticket metrics (2026-12-17)

Self-generated lab tickets, not production data. SLA target: 240 minutes to resolve.

| Tickets | Avg min | Median min | Max min | SLA met |
|---|---|---|---|---|
| 6 | 167.2 | 92 | 485 | 67% |

## Notes
- **Source:** GLPI tickets 3, 5, 7, 8, 9 and 10, exported with `scripts/export_tickets.py`. Tickets 1 and 2 were setup tests, and 4 and 6 are duplicates in the trash, so they aren't counted.
- **Rounding:** GLPI's export rounds times down to the minute. T-002 shows 485 minutes here and 486 in its worksheet, and T-006 shows 2 minutes (it took 2 min 33 s).
- **Who did the work:** I worked T-001 to T-004 myself, and they took 48 to 485 minutes. At my request, Claude Code ran most of T-005 (17 min) and all of T-006 (2 min) with scripts, so those two aren't a fair measure of a person working a ticket.
- **Why 2 tickets missed the SLA:** T-002 and T-003 were fixed in time, but they stayed open in GLPI for hours before I solved them. The clock only stops when the ticket is solved.

Regenerate this file:
```powershell
uv run scripts/export_tickets.py docs/tickets/tickets-export.csv
uv run scripts/ticket_metrics.py docs/tickets/tickets-export.csv --markdown docs/metrics-summary.md
```
The second command rewrites this file without these notes, so add them back after.
