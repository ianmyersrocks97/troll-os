# Windows recovery checks

Private development only. No model inference, live desktop input, GPU contention or host sleep. The [machine receipt](G1-windows-matrix.json) contains the revision bindings, hashes, observed commands and individual results. The [earlier failures](G1-recovery.json) remain recorded.

The original recovery contract and security tests passed **unchanged** under S15 at 8f66c2d. That controller uses DBOS compatibility ID b262ce80. The a2 controller at 9b1c432 uses 41b73338. Four old document pins require CRLF while the a2 checkout has LF. The files differ only by those line endings. The dispatcher checks the original exact bytes before dispatch. No modified inputs or new compatibility aliases were admitted. Running the old contract and corpus probe directly from the a2 directory remains unsupported.

The a2 Notes controller ran six fault checks with a separate disposable profile per check.

| Fault | Result |
|---|---|
| Disk full | Injected ENOSPC during staging. One ranking result, zero document deliveries. DBOS recorded ERROR. Restart refused replay, the third attempt parked, the next restart made no new attempt, and withdrawal succeeded. |
| Missing verifier | The unavailable S05 verifier prevented even the ranking result. Terminal failure parked and withdrawal succeeded. |
| Invalid HTML | Appended markup failed verification with no saved output. |
| SQLite lock | A separate writer held BEGIN IMMEDIATE. Hold was refused with unchanged history. After unlock, Hold succeeded and cancellation survived restart. |
| Pressure | Two failed attempts parked the task. Restart left it parked. |
| Stale worker | Lost authority prevented publication. The task held, then stayed cancelled after restart. |

A terminal DBOS failure requires dependency review. Same-job automatic recovery from ERROR is intentionally refused. The previous pre- and post-publication crash checks cover resumable workflows separately. No G1 or release promotion.

## Reproduction

Run in the Windows gates checkout. With no case name the command only inspects revisions and hashes. Append a single case name such as a2-disk or s15-security, or all to run ten checks including the two existing recovery exercises. The router launches each controller from its original reviewed path.

~~~powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB tools/g1_windows_matrix.py
~~~
