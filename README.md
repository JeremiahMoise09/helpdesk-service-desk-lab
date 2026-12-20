# Level 1 Service Desk Lab

This is a home lab where I practice Level 1 IT support. I made up a clinic group called Coralis Health and I work its IT desk. I run a real ticketing system (GLPI in Docker) with SLAs and a knowledge base, break a Windows 11 "user PC" on purpose, and work each problem as a help desk ticket. Then I built a monitor that lets the PC open its own tickets, including a security ticket for repeated failed sign-ins.

> **Scope note:** this is a home lab with self-generated tickets, not production support experience. All numbers are lab numbers.

## Results

| What | Result |
|---|---|
| Tickets worked | 6 (5 incidents, 1 service request), each with a linked KB article |
| Time to resolve | average 167.2 min, median 92 min, max 485 min |
| SLA met (4 hours to resolve) | 67% (4 of 6) |
| Monitor: time from fault to ticket | median 1.1-2.9 min for DNS, Remote Desktop, Print Spooler and brute force (3 runs each, one ticket per run) |
| Manual: time from fault to ticket | 7 to 294 min |

Details: [docs/metrics-summary.md](docs/metrics-summary.md) and [docs/time-to-ticket.md](docs/time-to-ticket.md).

## Tickets

| Ticket | Maria says | Root cause | Minutes | SLA | KB |
|---|---|---|---|---|---|
| [T-001](docs/tickets/T-001.md) | "Websites won't load" | DNS servers set to addresses that don't exist | 136 | met | [KB-001](docs/kb/KB-001.md) |
| [T-002](docs/tickets/T-002.md) | "IT can't connect to my PC" | Remote Desktop firewall rules disabled | 485 | missed | [KB-002](docs/kb/KB-002.md) |
| [T-003](docs/tickets/T-003.md) | "Can't print" | Print Spooler stopped and disabled | 315 | missed | [KB-003](docs/kb/KB-003.md) |
| [T-004](docs/tickets/T-004.md) | "Can't sign in to my PC" | Local account disabled | 48 | met | [KB-004](docs/kb/KB-004.md) |
| [T-005](docs/tickets/T-005.md) | "My computer is extremely slow" | PowerShell script stuck in a loop | 17 | met | [KB-005](docs/kb/KB-005.md) |
| [T-006](docs/tickets/T-006.md) | "Can I get 7-Zip installed?" | Software request | 2 | met | [KB-006](docs/kb/KB-006.md) |

T-002 and T-003 were fixed in time, but I left them open in GLPI for hours before solving them, and the SLA clock only stops when the ticket is solved. I worked T-001 to T-004 myself. Claude Code ran most of T-005 and all of T-006 with scripts at my request, so those two times aren't a fair measure of a person working a ticket.

## The PC that reports its own problems

`scripts/pc_monitor.py` runs inside the VM as a scheduled task under SYSTEM. Every 60 seconds it checks DNS, the Print Spooler, Remote Desktop, CPU and failed sign-ins. When a problem shows up twice in a row, it opens one GLPI ticket through the REST API with:

- the right category, both SLAs, and assignment to the technician (set by GLPI rules)
- a first-look diagnostics report and a link to the matching KB article
- for 5 or more failed sign-ins to one account in 10 minutes: a **[SOC]** ticket, priority High, mapped to **MITRE ATT&CK T1110 (Brute Force)**

It never opens a second ticket for a problem that is still open, and it queues tickets while GLPI is down. It signs in with a token-only, Self-Service API account that works only from the VM's network.

Limits: the high-CPU check took 8.5 to 15.7 minutes and only 2 of 3 runs were measured. The cause isn't confirmed; see the notes in [docs/time-to-ticket.md](docs/time-to-ticket.md).

## Architecture

```mermaid
flowchart LR
  subgraph Host["Windows host PC"]
    subgraph Docker
      GLPI["GLPI 10.0.28<br/>127.0.0.1:8080"] --- DB[(MariaDB)]
    end
    Scripts["Python scripts<br/>setup, faults, metrics"]
  end
  subgraph VM["VirtualBox: WIN11-USER01 (Windows 11 Enterprise eval)"]
    Monitor["pc_monitor.py<br/>scheduled task (SYSTEM)"]
  end
  Tech["Technician browser"] --> GLPI
  Tech -- "RDP 127.0.0.1:3390" --> VM
  Monitor -- "REST API via NAT 10.0.2.2:8080" --> GLPI
  Scripts -- "VBoxManage guest control" --> VM
  Scripts -- "docker exec" --> GLPI
```

## Tools

GLPI 10.0.28, MariaDB, Docker Compose, VirtualBox 7.2, Windows 11 Enterprise Evaluation, Remote Desktop, PowerShell, and Python 3.12 (standard library only, run with uv).

## Skills shown

- **Level 1 support workflow:** log, triage, update the caller in plain language, resolve, document, close
- **Ticketing system setup:** categories, priorities, users and profiles, SLAs (1 hour to own, 4 hours to resolve), business rules, knowledge base
- **Windows troubleshooting:** DNS, Print Spooler, local accounts, runaway processes, firewall, software install with winget
- **Network and remote support:** layered tests (adapter, gateway, IP, DNS, port), Remote Desktop
- **Security monitoring basics:** Windows event 4625 (failed sign-in), brute-force detection, MITRE ATT&CK mapping, SOC escalation, least-privilege API account
- **Scripting and automation:** Python, REST API, PowerShell, unit tests, VirtualBox and Docker automation

## Screenshots

| | |
|---|---|
| GLPI running | ![GLPI running](screenshots/02-glpi-running.png) |
| SLAs and categories | ![SLAs](screenshots/03-glpi-sla-and-categories.png) |
| Ticket with SLA | ![Test ticket](screenshots/04-test-ticket-sla.png) |
| Windows 11 VM and snapshot | ![VM](screenshots/05-vm-winver-and-snapshot.png) |
| Remote Desktop session | ![RDP](screenshots/06-rdp-session.png) |
| Diagnostics report | ![Diagnostics](screenshots/07-diagnostics-baseline.png) |
| Ticket metrics | ![Metrics](screenshots/08-ticket-metrics-output.png) |

## Folders

| Folder | Contents |
|---|---|
| `docker/` | Docker Compose setup for GLPI (localhost only) |
| `scripts/` | Python scripts (standard library only) |
| `tests/` | Unit tests for the scripts |
| `docs/tickets/` | Ticket write-ups and the GLPI CSV export |
| `docs/kb/` | Knowledge base articles |
| `docs/evidence/` | Diagnostic reports |
| `screenshots/` | Proof of each phase |

## Run it yourself

Needs Windows, Docker Desktop, VirtualBox and [uv](https://docs.astral.sh/uv/) (or Python 3.12+). No Python packages to install.

```powershell
uv run scripts/new_lab_env.py                              # random database passwords
docker compose -f docker/docker-compose.yml up -d          # start GLPI
uv run scripts/check_glpi.py                               # is it up, and private to this PC?
uv run scripts/initialize_glpi.py                          # categories, SLAs, users
uv run scripts/new_lab_vm.py <path to Windows 11 ISO>      # create the VM
uv run scripts/install_windows.py <path to Windows 11 ISO>  # install Windows, then restart it once
uv run scripts/finish_windows.py --snapshot                # standard user, checks, snapshot
uv run scripts/set_up_support.py <path to Python installer> # Python, Remote Desktop, baseline report
uv run scripts/inject_fault.py T-001                       # break the VM (see docs/fault-injection.md)
uv run scripts/set_up_monitor.py --vm                      # API account, rules, monitor in the VM
uv run scripts/measure_time_to_ticket.py                   # time from fault to ticket
uv run scripts/export_tickets.py docs/tickets/tickets-export.csv
uv run scripts/ticket_metrics.py docs/tickets/tickets-export.csv
uv run python -m unittest discover tests                   # run the tests
```

GLPI's first login is `glpi` / `glpi`. Change it right away. Passwords and API tokens go in git-ignored files (`docker/.env`, `secrets/`).

## What I learned

- Troubleshoot in layers. When ping by IP worked but names didn't resolve, I knew it was DNS and not "the internet," so I didn't waste time on the adapter or the router.
- Fixing the problem isn't the same as solving the ticket. The SLA clock only stops when the ticket is solved in GLPI, and I missed 2 SLAs because I left fixed tickets open for hours.
- I write the KB article right after the ticket while the steps are fresh. That way the next person can follow the fix without asking me.
- A bunch of failed sign-ins can look like a normal "I can't log in" call. When I counted event 4625 per account, it turned into a security ticket for the SOC instead.
- Automation needs limits. My monitor waits for 2 failed checks in a row, opens only one ticket per problem, and uses an API account that can't do anything else.

## Limits and not covered

- One VM and local accounts only, no Active Directory or Entra ID
- No Microsoft 365, Mac or mobile support
- The SLA calendar is 24/7, and there is no phone system
- The Windows evaluation license lasts 90 days

## Certifications this supports

CompTIA A+, Network+, Security+
