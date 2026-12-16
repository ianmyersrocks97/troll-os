# W33 recovery measurement

PASS on a new same-host synthetic W19 recovery at `36eb1d9b34e229736972b3d5a0a1ad9fb33aead4`. The unchanged contract ran in a fresh private Windows Job and its temporary profile was removed. Historical W27-SIM recovery totals remain unknown. No participant, device, model, network, credit or release claim.

| Driver connection | Frames | TX bytes | RX bytes | Work bytes | Copied bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lost peer | 12 | 2,467 | 1,501 | 664 | 0 |
| Fresh peer | 14 | 2,500 | 1,531 | 664 | 0 |

A Python call profiler observed the original `Pipe.hop` calls during `test_paired_trial.recovery`. Each frame records direction, payload length and copy-counter delta. Frame lengths plus two framing bytes each reconcile to the final pipe counters. Work covers first dispatch through answer. Both direct connections measured zero extra framing copies. The separate synthetic control passed 3, 128 and 5 bytes through the original forwarding branch with an inert post-bootstrap marker and measured 136 copied bytes. It exercised no second transport.

The two attempts used 256 input bytes for one distinct 128-byte checksum input, one retry and one accepted receipt. Recovery took 9,932,934,300 ns under instrumentation. Missing observations return unknown. Tests reject duplicate attempt IDs and claims for the same operation and public content digest, even under another label. Another digest counts separately. These checks issue no credits.

## Reproduction

From `D:/hive-work/hx-resume-20261213/integration` on `hx/next03-20261213`, after confirming the revision and STOP files, both commands below exited 0. The first creates a new record exclusively. Use a fresh run number to repeat the measurement. The second checks the existing record and current input hashes without starting a trial.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB ledger/overseer/packets/HX-MASTER/a1/recovery/measure.py run-01.json
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB ledger/overseer/packets/HX-MASTER/a1/recovery/measure.py verify run-01.json
```

Measured 2026-12-16T03:32:36.996810Z to 2026-12-16T03:33:39.472381Z. The full W19 contract child took 62.375 s. `run-01.json` records the private launch commands, interpreter, dependencies, trial hash and checks.

| File | SHA-256 |
| --- | --- |
| measure.py | `22f3362438a1293c2d5a0bbf3edefffe9d0db1258dc19a9daea719ce011b4b96` |
| run-01.json | `afb9a554b99a2c0590e9481620915b146702921c1ef4449e3d068b52a6dba6ae` |

