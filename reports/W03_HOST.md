# W03-HOST | Fixed extraction producer

**EXTEND** [W03-EXTRACT](W03_EXTRACT.md) for a synthetic HIVE-429 development check.
The [trusted host](../scaffold/durable/extract_host.py) loads the existing
`extract_verifier.py` from the exact bytes checked against the packet's SHA-256
`0e9fc6ae6808f6feaf755aa62ad62042de83386f03996fb69a363c02552a0c04`
(CRLF checkout). That adapter checks its existing LF scorer pin on each call.
The original interface remains callable. No registration or new receipt writer.

## Process and data flow

* Call `run(job, expected, binding_key=key, cancel=event)` on detached trusted inputs
  under the [existing contract](W03_EXTRACT.md). Use a fresh private 32-byte key
  retained for replay. Only the raw UTF-8 document goes down the input pipe.
  The host keeps the completion, target, key and bound decision. Keep all evidence
  private. A transport or verifier failure raises `BoundaryError`. A real scorer
  rejection returns `passed=False` with a non-null binding.
* Every call starts one fresh `/usr/bin/python3 -IB -S` with this fixed file.
  Its entry point exits before loading the verifier. It checks UID 1000, Python
  3.12.3, x86-64 Linux 6.18, one thread, fixed argv, only a constant locale
  and only stdin and joined stdout/stderr pipes. It sets no-new-privileges
  and applies a Landlock ABI 7 ruleset to itself with all 16 filesystem rights
  handled and no grants. See the coordinator's
  [ABI](../ledger/overseer/packets/W03/a1/s9-abi-probe.json) and
  [DrvFS](../ledger/overseer/packets/W03/a1/s9-drvfs-denial.json) captures.
* Read opens of a random target sentinel, the scorer and the adapter must
  each fail with EACCES. Only a distinct disposable sentinel receives a
  nontruncating write-open probe. It too must fail with EACCES. No probe
  writes bytes. The host requires the exact readiness line before sending
  the document. The fixed extractor takes the first nonblank labelled
  `name`, `city` or `code` line per field and reports Unicode character spans.
* A four-second deadline covers the exchange. The host polls at most 20 ms
  apart during pipe waits, checking the optional event and `ledger/overseer/STOP`.
  Limits are 50,000 characters and 200,000 UTF-8 bytes per direction, 96 MiB
  child address space and two CPU seconds after initialization. Core dumps are
  disabled in the child. Fixed code has no descendants. The host kills a still
  running child, waits, closes pipes and removes its packet-local scratch directory.
  The runner's `owned_run` writes output logs and starts feeding immediately.
  This handshake needs two live pipes and no raw logs, so the host uses
  `subprocess.Popen` directly with the runner's dedicated-session pattern.
* `replay(original, job, expected, binding_key=key)` calls the same verifier
  again for a prior pass and requires a fresh pass and constant-time binding
  equality. It runs no producer and writes no receipt or other effect.

## Reproduce from the assigned integration root

```powershell
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extract_host.py test
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extract_host.py contract
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extract_host.py security
```

[Builder checks](../scaffold/durable/test_extract_host.py) all exited 0.
Logs are private under `ledger/overseer/packets/W03-HOST/a1/builder-<mode>.log`.

| Mode | Checks | Evidence |
|---|---:|---|
| test | 3 | Unicode offsets pass. Two real verifications use one child. A genuine earlier code at the correct offsets loses to a revised code with `fact/span mismatch`. A test-injected malformed JSON completion gets a bound negative. |
| contract | 4 | Fresh scores can still pass after whitespace, job, equivalent target or key changes. Replay rejects each. Invalid jobs never start. A 200,000-byte input passes. Excess output and injected invalid transport fail closed. |
| security | 6 | Real denials precede document-only writes even with an inheritable host pipe and environment marker. Scorer and adapter hashes stay unchanged. A bad environment blocks startup. A stopped child is killed and reaped on timeout and cancellation. Tests check closed pipes, descriptor counts, scratch cleanup and indirect path rejection. Syscall failures, STOP and bad readiness use test controls only. |

The proof assumes a trusted host, checkout and standard library. It covers one
fixed data processor. Landlock here limits file opens. The test makes no
claim about arbitrary or malicious native code, same-host peers, network
confinement, or a production sandbox. Real models, holdouts, Store, DBOS,
live routes and wider W03 acceptance remain **NOT_RUN**.
