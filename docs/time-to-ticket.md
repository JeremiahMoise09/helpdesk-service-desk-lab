# Time to ticket: the PC monitor

Measured 2026-12-17 with `scripts/measure_time_to_ticket.py`. Raw runs: `time-to-ticket.csv`.
Each time is from breaking the VM to the monitor's ticket appearing in GLPI. Breaking it takes
30-60 seconds, so each run gives a range: from when breaking finished, to when it started.

| Fault | Runs | Tickets per run | Fastest | Median | Slowest |
|---|---|---|---|---|---|
| T-001 | 3 (3 with a ticket) | 1 | 1.0-2.1 min | 1.2-2.9 min | 1.9-3.0 min |
| T-002 | 3 (3 with a ticket) | 1 | 1.1-2.0 min | 1.1-2.4 min | 1.4-3.0 min |
| T-003 | 3 (3 with a ticket) | 1 | 1.4-2.1 min | 1.8-2.7 min | 1.9-2.9 min |
| BRUTE-FORCE | 3 (3 with a ticket) | 1 | 1.0-2.2 min | 1.1-2.4 min | 2.5-4.1 min |
| T-005 | 2 (2 with a ticket) | 1 | 8.5-9.9 min | 11.5-12.8 min | 14.6-15.7 min |

## Manual vs. automatic

| Fault | Manual: fault left broken to ticket opened | Monitor: median |
|---|---|---|
| T-001 DNS | 294 min (included a break, not confirmed) | 1.2-2.9 min |
| T-002 Remote Desktop | 7 min | 1.1-2.4 min |
| T-003 Print Spooler | 42 min | 1.8-2.7 min |
| T-004 Disabled account | 18.5 min | not monitored |
| T-005 High CPU | 10 min | 11.5-12.8 min |
| Brute force | not worked manually | 1.1-2.4 min |

The manual times come from the session log: when the fault script finished, and when the ticket was
opened in GLPI (tickets 3, 4, 6, 8 and 9). In the lab I was told the PC was broken, so a real user
would likely take longer to notice and call.

## Notes
- **Every DNS, Remote Desktop, Print Spooler and brute-force run opened exactly one ticket.** No duplicates and no misses in 12 runs. Each ticket had the right category, the SLAs, the diagnostics report and a KB link, and was assigned to jeremiah.tech. The brute-force tickets were marked [SOC], priority High, mapped to MITRE ATT&CK T1110.
- **High CPU (T-005) is slow and only 2 of 3 runs were measured.** Run 1's ticket came after the script's 8-minute wait, and run 2's after the measurement was stopped because the host ran out of memory, so both were added by hand from GLPI. Run 3 was not done. The likely reason, not confirmed: the stuck loop runs at Idle priority, which was changed after it froze the VM twice, so on a busy VM it may get less than the 80% of a core the monitor looks for. At normal priority the VM froze, so this fault doesn't work well in this lab.
- **Lab limits:** one VM, faults made by a script, and the host often had less than 1 GB of memory free. These are lab numbers, not production results.

Regenerate the table at the top with `uv run scripts/measure_time_to_ticket.py` (it rewrites this file without these sections, so add them back after).
