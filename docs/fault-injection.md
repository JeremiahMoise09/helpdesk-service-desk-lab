# How each PC fault is created

**Spoiler:** this page names the cause of each ticket. The faults are made on purpose in the lab VM.

Before every ticket, restore the `baseline-v2` snapshot (T-001 used the older `baseline-rdp-ready`), start the VM, and sign in as `labadmin` in the VirtualBox window.

| Ticket | Command on the host PC | What it does |
|---|---|---|
| T-001 | `uv run scripts/inject_fault.py T-001` | Sets the DNS servers to `192.0.2.53` and `2001:db8::53`. Both addresses are reserved for documentation, so nothing ever answers. |
| T-002 | `uv run scripts/inject_fault.py T-002` | Turns off the Windows Firewall rules that let Remote Desktop in. Remote Desktop itself stays on. The script then tries to connect from the host PC, to prove it is really blocked. |
| T-003 | `uv run scripts/inject_fault.py T-003` | Stops the Print Spooler service and disables it, so restarting the PC doesn't fix it. |
| T-004 | `uv run scripts/inject_fault.py T-004` | Disables Maria's account (`labuser`). Her password doesn't change, and the account isn't locked. |
| T-005 | `uv run scripts/inject_fault.py T-005` | Starts 1 hidden PowerShell process that loops forever, so 1 of the VM's 4 CPU cores stays busy (2 loops froze the whole VM). Restarting the VM ends them, so don't restart it before the ticket is worked. |

Add `--test` to break, check and undo the fault, or `--undo` to only undo it.

**Trap in T-002:** `Test-NetConnection 127.0.0.1 -Port 3390` can still say `True` during the fault, because VirtualBox itself holds that port open on the host. Test with a real Remote Desktop connection.
