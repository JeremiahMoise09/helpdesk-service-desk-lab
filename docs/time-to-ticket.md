# Time to ticket: the PC monitor

Measured 2026-12-17 with `scripts/measure_time_to_ticket.py`. Raw runs: `time-to-ticket.csv`.
Each time is from breaking the VM to the monitor's ticket appearing in GLPI. Breaking it takes
30-60 seconds, so each run gives a range: from when breaking finished, to when it started.

| Fault | Runs | Tickets per run | Fastest | Median | Slowest |
|---|---|---|---|---|---|
| T-001 | 1 (1 with a ticket) | 1 | 1.9-3.0 min | 1.9-3.0 min | 1.9-3.0 min |
| T-002 | 1 (1 with a ticket) | 1 | 1.1-2.4 min | 1.1-2.4 min | 1.1-2.4 min |
| T-003 | 1 (1 with a ticket) | 1 | 1.9-2.9 min | 1.9-2.9 min | 1.9-2.9 min |
