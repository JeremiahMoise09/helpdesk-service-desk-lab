# Progress

**Next session starts at:** T-006 (7-Zip software request). Restore `baseline-v2` before it.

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
- [x] **Phase 4: Build the Windows 11 VM** (screenshot 05)
  - [x] `scripts/new_lab_vm.py` creates WIN11-USER01 with EFI, TPM 2.0 and Secure Boot
  - [x] `scripts/install_windows.py` installs Windows with no clicking
  - [ ] Optional: fix the slow USB connection to X: (decided to install at the slow speed for now)
  - [x] Install Windows (about 38 minutes on the slow USB connection)
  - [x] `scripts/finish_windows.py` creates `labuser`, passes 11 checks and takes the `clean-baseline` snapshot
  - [x] Screenshot: `05-vm-winver-and-snapshot.png`
- [x] **Phase 5: Remote Desktop and diagnostics script** (screenshots 06, 07)
  - [x] `scripts/collect_diagnostics.py` written and tested on the host PC
  - [x] `scripts/set_up_support.py` installs Python in the VM, turns on Remote Desktop and saves the healthy baseline report (8 checks pass)
  - [x] Connect from this PC as `labuser` with Remote Desktop, screenshot `06-rdp-session.png`
  - [x] Take the `baseline-rdp-ready` snapshot
  - [x] Screenshot: `07-diagnostics-baseline.png`
- [ ] **Practice: 6 tickets and 6 KB articles**
  - [x] T-001 Wrong DNS server
    - [x] Fault script, its unit tests and the ticket worksheet are ready
    - [x] Fault tested in the VM: only DNS breaks, and undoing it works
    - [x] Worked as GLPI ticket 3: solved in 136 minutes (SLA met), write-up and KB-001 drafted
    - [x] KB-001 added to GLPI and linked, ticket closed by Maria (the correction follow-up was skipped: GLPI does not allow follow-ups on closed tickets, so the worksheet and KB carry the right command)
  - [x] T-002 RDP blocked by firewall
    - [x] Fault script, its unit tests and the ticket worksheet are ready
    - [x] Fault tested in the VM: only Remote Desktop breaks, and undoing it works
    - [x] Worked as GLPI ticket 5: fixed, tested and closed by Maria, but the SLA was missed (486 minutes, limit 240)
    - [x] KB-002 written and added to GLPI
    - [x] KB-002 linked to ticket 5 and given its full title in GLPI
  - [x] T-003 Print Spooler stopped
    - [x] Fault script, its unit tests and the ticket worksheet are ready
    - [x] Fault tested in the VM: only printing breaks, and undoing it works
    - [x] Worked as GLPI ticket 7: printing fixed at 18:28, but solved in GLPI at 23:00, so the SLA was missed (315 minutes, limit 240)
    - [x] KB-003 written, added to GLPI and linked
    - [x] Solution approved by Maria at 23:19, which closed the ticket
  - [x] T-004 Disabled account
    - [x] Fault script, its unit tests and the ticket worksheet are ready
    - [x] Fault tested in the VM: only Maria's account is disabled, her sign-in is refused, and undoing it works
    - [x] Worked as GLPI ticket 8: solved in 48 minutes (SLA met) and closed by Maria
    - [x] KB-004 written, added to GLPI and linked
  - [x] T-005 High CPU
    - [x] Fault script, its unit tests and the ticket worksheet are ready
    - [x] Fault tested in the VM: one stuck PowerShell loop, checks pass, and undoing it works
    - [x] Worked as GLPI ticket 9: solved in 17 minutes (SLA met) and closed by Maria at 18:26
    - [x] KB-005 written, added to GLPI and linked
    - Claude Code ran the diagnosis after Task Manager, the fix and the GLPI updates at Jeremiah's request, and the worksheet says so
  - [ ] T-006 Software request (7-Zip)
- [ ] **Phase 6: Ticket metrics script** (screenshot 08)
  - [x] `scripts/ticket_metrics.py` written and tested on made-up data
  - [ ] Run it on the real GLPI export after the 6 tickets
- [ ] **Phase 7: The PC that reports its own problems** (screenshot 09)
  - [ ] Python monitor in the VM detects faults and opens GLPI tickets by itself
  - [ ] Repeated failed sign-ins become a security ticket marked for SOC escalation
  - [ ] Measure time-to-ticket, manual vs. automatic
- [ ] **Phase 8: Publish** (screenshot 10)

## Decisions

- **Official `glpi/glpi:10.0.28` image** instead of `diouxx/glpi`. The other image is about 2 years old and installs the latest GLPI by default, which may not match the 10.x menus.
- **All code is Python**, standard library only, so there is nothing to install. It replaced earlier PowerShell and PHP versions. Docker config stays in YAML and INI because Docker and PHP need those formats.
- **Theme: the IT desk of Coralis Health, a fictional clinic group.** The focus is spotting security incidents that first look like normal support tickets.
- **One custom feature instead of publishing an app.** GLPI is already a finished product, so a monitor that opens its own tickets shows more original work. It comes after the 6 manual tickets, so there is an honest "before" time to compare with.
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
- **The baseline report showed home network details.** It included the home router's address and the internet provider's name. The script now hides both before saving the report to the repo.
- **A healthy PC looked broken.** The report listed a Remote Desktop firewall rule as DISABLED. It belongs to a separate WebSocket feature that is off on the clean VM, so the report now skips it.
- **The VM froze while shutting down.** Remote Desktop and screen capture stopped responding, and over 20 seconds the VM used about 2 CPU cores with no disk activity. An open port 3390 proved nothing, because VirtualBox holds it open, so I checked for a real Remote Desktop reply. Cause not confirmed; the PC was very low on memory (0.5 GB free). Forced it off and restored `baseline-rdp-ready`, and Remote Desktop answered again.
- **T-001 fault changed before use.** The plan only replaced the IPv4 DNS server, but the VM also has an IPv6 one that could have kept websites working. The fault now replaces both, and the script checks that only DNS broke.
- **Ticket times reconstructed from evidence.** I didn't write down when each T-001 check happened. The times come from GLPI, the diagnostics report filenames and the VM's PowerShell log. Two steps had no record, so the write-up gives a time range for them instead of a guess.
- **Wrong command in the first T-001 write-up.** It said `Get-DnsClientServerAddress` (which only shows settings) instead of `Set-...`. Fixed in the worksheet and KB-001. GLPI does not allow follow-ups on a closed ticket, so the linked KB article carries the correct command. I did not edit the GLPI database directly, because that would bypass its history.
- **T-002 plan check was wrong.** The plan tests port 3390 with `Test-NetConnection`, but VirtualBox holds that port open even when the VM blocks Remote Desktop. The fault script asks for a real Remote Desktop reply instead.
- **The VM keeps freezing for a while.** On 2026-12-15 its clock stopped from 12:35 to 14:23, then twice more for 2 to 3 minutes. My first guess was sleep, but the VM has no sleep modes and its event log shows none. The host had as little as 0.5 GB of RAM free and keeps its page file on a hard disk, so low memory is the likely cause, not confirmed. Close other apps before starting the VM.
- **New snapshot `baseline-v2`.** Every restore made Windows install the same update again. The new snapshot has the update, and the screen never turns off, so a black screen means a real problem.
- **Script waited forever for a one-line answer.** PowerShell turned a single line plus the end marker into `TrueDONE`, so the script never saw `DONE`. Fixed, with a test that runs real PowerShell.
- **T-002: a new error after the fix was a different problem.** The first Remote Desktop session dropped after about 30 seconds. The VM's log showed the Remote Desktop display driver (`RdpIdd.dll`) had crashed, so the firewall fix was fine. A second try with a smaller window stayed up. The cause of the crash is unknown.
- **Before Phase 6, decide what to do with practice tickets 1, 2 and 4 in GLPI.** 1 and 2 are setup tests, and 4 is a duplicate in the trash. They could skew the metrics.
- **The VM didn't wake up properly from a saved state.** On 2026-12-16 it stalled and stopped taking commands after being saved mid-run. Restoring `baseline-v2` and booting fresh fixed it.
- **Solve the ticket as soon as the fix is tested.** T-003 was fixed 43 minutes after it was opened, but it missed the SLA because it stayed open until 23:00.
- **The fault script lost letters when the VM was slow.** The Run box opened late, so `-ExecutionPolicy` arrived as `ecutionPolicy` and nothing ran. The script now checks that its command started, and types it again if it didn't.
- **Two stuck loops froze the whole VM (T-005).** On 2026-12-17 the screen and guest commands stopped within seconds. One loop on 4 cores works. VirtualBox runs on top of Hyper-V here, which may be the reason (not confirmed).
- **The UAC prompt can open after the script presses Yes.** The script then hung for 8 minutes, because guest commands had no time limit on the host side. It now presses Yes again while it waits, and a guest command gives up after 120 seconds.
- **T-005: the disk looked like the problem.** Task Manager showed the disk at 97%, but it came from Microsoft Defender updating, and it stopped on its own. The CPU loop was the real cause.
- **Ticket 9 was opened without SLAs.** It was created from the `glpi` account and had no SLA attached. The SLAs were added afterwards, and GLPI calculated the deadlines from the opening time.
