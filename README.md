# Level 1 Service Desk Lab

> **Status: in progress.** See [PROGRESS.md](PROGRESS.md) for what is done so far.

A home lab that simulates Level 1 IT support. The goal is to run a real ticketing system, break a Windows 11 "user PC" on purpose, and work each problem like a help desk ticket.

> **Scope note:** this is a home lab with self-generated tickets, not production support experience.

## Planned setup

- **Ticketing system:** GLPI and MariaDB in Docker, reachable from this PC only (`http://localhost:8080`)
- **User PC:** a Windows 11 Enterprise evaluation VM in VirtualBox, supported over Remote Desktop
- **Tickets:** 5 incidents and 1 service request, each with a knowledge base article
- **Scripts:** PowerShell for first-look diagnostics and ticket metrics

## Folders

| Folder | Contents |
|---|---|
| `docker/` | Docker Compose setup for GLPI |
| `scripts/` | PowerShell scripts, plus the GLPI setup script |
| `tests/` | Pester tests for the metrics script |
| `docs/tickets/` | Ticket write-ups |
| `docs/kb/` | Knowledge base articles |
| `docs/evidence/` | Diagnostic reports |
| `screenshots/` | Proof of each phase |
