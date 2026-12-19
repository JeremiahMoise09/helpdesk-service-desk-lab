# Resume bullets and interview story

Lab project, not production experience. Numbers come from `docs/metrics-summary.md` and `docs/time-to-ticket.md`.

## Resume bullets

- Built a Level 1 service desk lab with self-hosted GLPI (Docker Compose) and a Windows 11 VM. Set up ticket categories, 1-hour and 4-hour SLAs and a knowledge base, then resolved and documented 6 simulated tickets (DNS, RDP firewall, Print Spooler, disabled account, high CPU, software request), each with a linked KB article.
- Wrote Python scripts for layered network and service diagnostics and for ticket metrics from GLPI CSV exports: average 167 min and median 92 min to resolve, 4 of 6 tickets within the 4-hour SLA.
- Built a Python monitor that runs as a Windows scheduled task and opens GLPI tickets through the REST API, with diagnostics and a KB link attached. It cut the lab's time from fault to ticket from 7-294 min (manual) to a median of about 1-3 min, with one ticket per fault in 12 of 12 runs.
- Turned 5+ failed sign-ins in 10 minutes (Windows event 4625) into a high-priority SOC ticket mapped to MITRE ATT&CK T1110, using a least-privilege, token-only API account.

## Interview story

"I built a home service desk lab. GLPI runs in Docker as the ticketing system, with SLAs and a knowledge base, and a Windows 11 VM is the user's PC. I broke it six ways, like bad DNS, a blocked Remote Desktop rule and a stopped Print Spooler, and worked each one as a Level 1 ticket: update the user, fix it, write the KB article. I missed two SLAs because I fixed the problem but left the ticket open, which taught me the clock only stops in the system. Then I wrote a monitor that lets the PC open its own tickets in about two minutes instead of waiting for a call, and it flags repeated failed sign-ins as a possible brute-force attack for the security team. It's a lab, not production, but it taught me to troubleshoot in layers and to document so the next person can reuse the fix."
