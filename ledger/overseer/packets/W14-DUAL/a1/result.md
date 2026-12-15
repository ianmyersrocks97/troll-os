# W14-DUAL a1 · builder handoff

EXTEND. Commit 250d1c3f3adfa9367856ccfffdbd33e9b9faa0a1 from 5c7f70a. Eleven additions only. No verdict. See reports/W14_DUAL.md for protocol, overlays, dependencies and limits.

Both commands exited 0 in the existing WSL hexgenie distro, uid 1000.

```powershell
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB scaffold/workspace/test_linux_genie.py --security
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB scaffold/workspace/test_linux_genie.py
```

Final logs are linux-security.log and linux-contract.log. Earlier pilot.log records an expected policy identity fence after a security test changed policy ctime. The suite now restarts after the fault. end-to-end.log predates the question field.

The W28 worker returned two policy receipts and two S05 verdicts. Its held checkpoint survived process kill and restart. Resume and replay kept one result and one saved receipt. Edited reopen, checklist, cancellation, missing state and tampering were exercised. The payload stages 88 files with digest 634e7fe9fc8a547b5259068103698a9a54dfff018c8d6a0fdf98d442b33c09e3.

GTK3 typelib and DBOS absent. Guest, GTK, native Windows regression, systemd, power loss and model execution remain NOT_RUN. This slice uses W28's synchronous Journey methods, original HIVE Store and isolated resource accounting. Cancellation waits at barriers. No live service activation or dependency installs.
