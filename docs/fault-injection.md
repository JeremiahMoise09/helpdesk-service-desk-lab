# How each PC fault is created

**Spoiler:** this page names the cause of each ticket. The faults are made on purpose in the lab VM.

Before every ticket, restore the `baseline-rdp-ready` snapshot, start the VM, and sign in as `labadmin` in the VirtualBox window.

| Ticket | Command on the host PC | What it does |
|---|---|---|
| T-001 | `uv run scripts/inject_fault.py T-001` | Sets the DNS servers to `192.0.2.53` and `2001:db8::53`. Both addresses are reserved for documentation, so nothing ever answers. |

Add `--test` to break, check and undo the fault, or `--undo` to only undo it.
