# Checking the existing Linux runtime and recovery

Use the dedicated `hexgenie` distro as the non-root `hexgenie` user. Keep the
checkout on its Windows mount and use ext4 for the virtual environment, wheel
cache and recovery state. The following commands reuse `venv-r2` and the
existing plan. No download, installation, model or gateway is required.

## Verify the runtime first

Start PowerShell in the checkout root. The lock must have LF endings and
SHA-256 `ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1`.
The reviewed plan has SHA-256 `50d6bb16a4ab546fa14e78ccba2350bd63658fa896309c0c605fac5d88055169`.
The verifier uses the checkout lock and requires the full 11-package Linux
closure. When the lock changes, review the closure against
`linux_wheel_plan.closure()` on the pinned planning runtime.

```powershell
$wslArgs = @('-d', 'hexgenie', '-u', 'hexgenie', '--exec')
$root = wsl.exe @wslArgs wslpath -a .
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve checkout' }
$durable = "$root/scaffold/durable"
$base = '/home/hexgenie/s0-06'
$plan = '/mnt/d/Plans/hexGenieOS/evidence/s0-06-builder/linux-wheel-plan-3.json'
$clean = @('/usr/bin/env', '-i', 'HOME=/home/hexgenie', 'USER=hexgenie',
           'PATH=/usr/bin:/bin', 'LANG=C.UTF-8', 'DBOS_DISABLE_TELEMETRY=true',
           'DO_NOT_TRACK=1', 'HIVE_EXECUTOR_SRC=/mnt/c/hive-work/cmp/scripts/project_run.py',
           "PY=$base/venv-r2/bin/python")
wsl.exe @wslArgs @clean /usr/bin/python3 -IB "$durable/linux_wheel_install.py" verify $plan "$base/venv-r2" "$base/wheels"
if ($LASTEXITCODE -ne 0) { throw 'Runtime verification failed' }
```

Expect 648 matching files and 11 distributions. The check covers installed
wheel files under `site-packages`, excluding generated `__pycache__` directories.
It does not attest the Python executable or the host. A refusal stops the run.
Use a separate private cache for any future approved clean installation.

## Run the recovery matrix

Continue in the same PowerShell session after checking the result.

```powershell
wsl.exe @wslArgs @clean /bin/sh "$durable/run_matrix_wsl.sh"
if ($LASTEXITCODE -ne 0) { throw 'Recovery matrix failed' }
$work = wsl.exe @wslArgs @clean mktemp -d "$base/check-XXXXXXXX"
if ($LASTEXITCODE -ne 0) { throw 'Unable to create fresh state' }
wsl.exe @wslArgs @clean /bin/bash "$durable/test_crash_resume.sh" --workdir $work --out "$work/matrix.json"
if ($LASTEXITCODE -ne 0) { throw 'Acceptance matrix failed' }
```

The first launcher prints its private work directory and report path. An
optional explicit output path must be new. Both launchers run the sibling
`crash_matrix.py` in this checkout. Both reports must show six passing
SIGKILL cases including the torn receipt, both sabotage controls caught and
the validator negatives passing. Each case must use `executor-functions`,
match the receipt checkpoint and leave one receipt after the repeated start.

These runs exercise recovery with a stub route. The model route remains
`NOT_RUN`. See [W05 gaps and recovery limits](W05_GAPS.md) for the parent
results and reconciliation rules.
