# Progress

**Next session starts at:** Phase 1 - download the Windows 11 ISO and take screenshot 01. Phase 2 can start while the ISO downloads.

## Phases

- [ ] **Phase 1: Scaffold and preflight**
  - [x] Create folders, `.gitignore`, README and this file
  - [x] Create the GitHub repo and push
  - [x] Install VirtualBox (7.2.22, default VM folder set to `X:\VMs`)
  - [ ] Download the Windows 11 Enterprise Evaluation ISO to `X:\isos\`
  - [ ] Screenshot: `screenshots/01-preflight-checks.png`
- [ ] **Phase 2: Run GLPI in Docker** (screenshot 02)
- [ ] **Phase 3: Configure GLPI** - categories, SLAs, users, knowledge base (screenshots 03, 04)
- [ ] **Phase 4: Build the Windows 11 VM** - then test its speed before going on (screenshot 05)
- [ ] **Phase 5: Remote Desktop and diagnostics script** (screenshots 06, 07)
- [ ] **Practice: 6 tickets and 6 KB articles**
  - [ ] T-001 Wrong DNS server
  - [ ] T-002 RDP blocked by firewall
  - [ ] T-003 Print Spooler stopped
  - [ ] T-004 Disabled account
  - [ ] T-005 High CPU
  - [ ] T-006 Software request (7-Zip)
- [ ] **Phase 6: Ticket metrics script** (screenshot 08)
- [ ] **Phase 7: Publish** (screenshot 09)

## Decisions

- **Official `glpi/glpi:10.0.28` image** instead of `diouxx/glpi`. The other image is about 2 years old and installs the latest GLPI by default, which may not match the 10.x menus.
- **VM and ISO live on X:** because C: does not have enough free space.

## Notes / Issues

- Docker Desktop keeps its images in a disk file on C:, so image downloads land on C: by default. Moving that file would also move other containers' data onto exFAT, so the GLPI and MariaDB images stay on C:. Both are downloaded.
