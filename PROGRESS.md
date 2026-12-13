# Progress

**Next session starts at:** Phase 4 - take screenshot 05 (winver plus the snapshot list), then start Phase 5.

## Phases

- [x] **Phase 1: Scaffold and preflight**
  - [x] Create folders, `.gitignore`, README and this file
  - [x] Create the GitHub repo and push
  - [x] Install VirtualBox (7.2.22, default VM folder set to `X:\VMs`)
  - [x] Download the Windows 11 Enterprise Evaluation ISO to `X:\isos\`
  - [x] Screenshot: `screenshots/01-preflight-checks.png`
- [x] **Phase 2: Run GLPI in Docker**
  - [x] Compose file, random lab passwords, both containers running
  - [x] `scripts/check_glpi.py` passes, and data survives recreating the containers
  - [x] Log in and change the default `glpi` password
  - [x] Screenshot: `screenshots/02-glpi-running.png`
- [x] **Phase 3: Configure GLPI**
  - [x] `scripts/initialize_glpi.py` creates the categories, SLAs, users and KB categories, and turns off the sample accounts
  - [x] Set passwords for `maria.lopez` and `jeremiah.tech`
  - [x] Test ticket: New -> Processing -> Solved, with both SLAs
  - [x] Screenshot: `03-glpi-sla-and-categories.png` (shows the SLAs)
  - [x] Screenshot: `04-test-ticket-sla.png`, taken after the ticket is submitted
- [ ] **Phase 4: Build the Windows 11 VM** (screenshot 05)
  - [x] `scripts/new_lab_vm.py` creates WIN11-USER01 with EFI, TPM 2.0 and Secure Boot (never started yet)
  - [x] `scripts/install_windows.py` installs Windows with no clicking
  - [ ] Optional: fix the slow USB connection to X: (decided to install at the slow speed for now)
  - [x] Install Windows (about 38 minutes on the slow USB connection)
  - [x] `scripts/finish_windows.py` creates `labuser`, passes 11 checks and takes the `clean-baseline` snapshot
  - [ ] Screenshot: `05-vm-winver-and-snapshot.png`
- [ ] **Phase 5: Remote Desktop and diagnostics script** (screenshots 06, 07)
  - [x] `scripts/collect_diagnostics.py` written and tested on the host PC
  - [ ] Install Python in the VM, turn on RDP, run the script there, take the `baseline-rdp-ready` snapshot
- [ ] **Practice: 6 tickets and 6 KB articles**
  - [ ] T-001 Wrong DNS server
  - [ ] T-002 RDP blocked by firewall
  - [ ] T-003 Print Spooler stopped
  - [ ] T-004 Disabled account
  - [ ] T-005 High CPU
  - [ ] T-006 Software request (7-Zip)
- [ ] **Phase 6: Ticket metrics script** (screenshot 08)
  - [x] `scripts/ticket_metrics.py` written and tested on made-up data
  - [ ] Run it on the real GLPI export after the 6 tickets
- [ ] **Phase 7: Publish** (screenshot 09)

## Decisions

- **Official `glpi/glpi:10.0.28` image** instead of `diouxx/glpi`. The other image is about 2 years old and installs the latest GLPI by default, which may not match the 10.x menus.
- **All code is Python**, standard library only, so there is nothing to install. It replaced earlier PowerShell and PHP versions. Docker config stays in YAML and INI because Docker and PHP need those formats.
- **VM and ISO live on X:** because C: does not have enough free space.

## Notes / Issues

- Docker Desktop keeps its images in a disk file on C:, so image downloads land on C: by default. Moving that file would also move other containers' data onto exFAT, so the GLPI and MariaDB images stay on C:. Both are downloaded.
- **X: is slow.** Hashing the 7.66 GB ISO took over 10 minutes, so I measured the drive: a Samsung T9 SSD read at only 36 MB/s. That is typical of a USB 2.0 connection, so the cable or port is the likely cause. Windows later confirmed it: the drive supports 10 Gbps but is connected at USB 2.0 speed (480 Mbps). Not fixed yet; retest before building the VM.
- **Password script failed on first run.** `New-LabEnv.ps1` used `$PSScriptRoot` as a `param()` default, which is empty in PowerShell 5.1 when a script runs with `-File`. Moved it into the script body. The compose file refused to start without passwords, so GLPI never ran with blank ones.
- **Technician got the wrong profile.** GLPI said the `jeremiah.tech` account was created, but the database showed Self-Service instead of Technician. New users get the default profile when the script runs without an admin logged in. Fixed by setting the profile directly, and the script now reads it back to check.
- **Ticket clock was 5 hours ahead.** Both containers ran on UTC. Set `TZ` in the compose file and `date.timezone` for PHP, then confirmed the PC, PHP and database clocks match.
- **Metrics script trap, fixed before use.** In PowerShell 5.1, `.Count` is empty when only one object matches, so one SLA-met ticket would have shown as 0%. Wrapped the results in `@()` and added a test for it.
- **Diagnostics script hid a permissions error.** Without admin rights, the firewall rules came out blank with no explanation in the report. It now says to run as Administrator. It also listed itself as a busy process, so it now leaves itself out.
- The PowerShell notes above are from the first version of the scripts, before the move to Python.
- **Setting up GLPI without PHP.** The Python script uses GLPI's REST API, which is off by default. It turns the API on for this PC only and always turns it off again. Tested with a wrong password too, to prove the API doesn't get left on.
- **Diagnostics in Python.** `ping` reports success for "Destination host unreachable", so the script looks for a real reply. DNS is tested with `nslookup`, so a cached answer can't hide a DNS fault.
- **VM froze on a black screen.** It hung in the firmware before Windows setup started. The log showed VirtualBox running on top of Hyper-V, which Docker needs, and stopping at `PciHostBridgeDxe`. That matches VirtualBox bug #799: VMs with exactly 2 CPUs can hang this way. Changed the VM to 4 CPUs and it started.
- **Second install attempt used the wrong disc.** The first try had swapped the Windows ISO for a small generated one, and the script reused whatever was attached. It now takes the ISO path directly.
- **Couldn't run commands in the VM after the install.** `sc query VBoxService` showed error 1077: the service had not been started since boot. Restarting Windows fixed it.
- **UAC blocked the setup commands.** Commands sent from the host run without admin rights, even as an administrator. The script now opens an admin window on the VM's desktop and approves the UAC prompt, instead of turning UAC off. The checks run there too, so "file not found" can't really mean "not allowed to look".
