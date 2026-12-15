# W34 offline rollback drill

**Release BLOCKED. VM and signature verification NOT_RUN.** This extends W20 and S0-09 (`EXTEND`). The historical shell marked any nonzero unsigned switch exit as a refusal. With otherwise matching observations, simulated SSH exit 255 and no policy evidence satisfied its PASS predicate. The [development evaluator](../os-image/scripts/rollback_drill.py) rejects that same attempt at `switch-unsigned`.

## Replay in PowerShell from the integration root

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$run = 'a' * 32
$v1 = 'sha256:' + '1' * 64
$v2 = 'sha256:' + '2' * 64
$unsigned = 'sha256:' + '3' * 64
& $py -IB -c "import runpy; t=runpy.run_path('os-image/tests/test_rollback_drill.py'); print(t['wire'](t['capture']()).decode())" |
    & $py -IB os-image/scripts/rollback_drill.py $run $v1 $v2 $unsigned
foreach ($mode in 'test','contract','security') {
    & $py -IB os-image/tests/test_rollback_drill.py $mode
}
& $py -IB os-image/tests/test_source_identity.py contract
```

The first pipeline uses synthetic data from [capture()](../os-image/tests/test_rollback_drill.py). Exit 0 and `matched: true` mean the supplied observations fit the profile. A mismatch returns 1 and a fixed diagnostic. All three test modes returned 0, including the historical counterexample, ten CLI checks and malformed, stale, substituted and interrupted attempts. The unchanged [W20 contract](W20_SOURCE.md) replayed twice with SHA-256 `8fddf103d1afdce98e113a103309cddd5451fc7ab86c5fa2950d129610a2285d`.

## Observer contract

The trusted caller supplies a unique run challenge (32 lowercase hex digits) and three distinct expected `sha256:` digests (64 lowercase hex digits) in v1, v2, unsigned order. Obtain these independently of stdin. Only untrusted capture bytes go on stdin, one UTF-8 JSON array up to 16,384 bytes. Every event must carry that run, successful transport, the exact phase and its boot identifier. Extra fields, duplicate keys and coercions fail.

1. Observe healthy v1 on boot A.
2. Require an unsuccessful switch and a signature policy denial for a missing signature. The switch target and policy subject must both identify the expected unsigned digest in the historical image repository.
3. Recheck healthy v1 on A with nothing staged.
4. Require successful staging of v2 on A.
5. Observe v2-drill on fresh boot B. Require the failed gateway's `ExecStartPre=/bin/false` exit 1 and exactly the inactive gateway and liveness failures.
6. Require successful rollback targeting the original v1 on B.
7. Observe healthy v1 on fresh boot C.

Each observation checks status, staged state, health digest, release, exit, failures and gateway state. The phase names, releases, staging fields and refusal code 1 are local test conventions. A live adapter would need validation against the actual tools. This stateless checker cannot authenticate observations or detect a forged transcript or reused challenge. It performs no guest, network, signing or deployment actions. The historical source pins and all W20 release holds remain in force.
