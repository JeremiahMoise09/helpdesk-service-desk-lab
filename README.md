# Level 1 Service Desk Lab

> **Status: in progress.** See [PROGRESS.md](PROGRESS.md) for what is done so far.

A home lab that simulates Level 1 IT support. The goal is to run a real ticketing system, break a Windows 11 "user PC" on purpose, and work each problem like a help desk ticket.

> **Scope note:** this is a home lab with self-generated tickets, not production support experience.

## Planned setup

- **Ticketing system:** GLPI and MariaDB in Docker, reachable from this PC only (`http://localhost:8080`)
- **User PC:** a Windows 11 Enterprise evaluation VM in VirtualBox, supported over Remote Desktop
- **Tickets:** 5 incidents and 1 service request, each with a knowledge base article
- **Scripts:** Python for setup, first-look diagnostics and ticket metrics

## Folders

| Folder | Contents |
|---|---|
| `docker/` | Docker Compose setup for GLPI |
| `scripts/` | Python scripts (standard library only) |
| `tests/` | Unit tests for the scripts |
| `docs/tickets/` | Ticket write-ups |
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
uv run python -m unittest discover tests                   # run the tests
```

GLPI's first login is `glpi` / `glpi`. Change it right away.
