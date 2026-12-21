# Windows entry point for the frozen-snapshot verifier.
#   .\evaluator\verify_frozen_snapshot.ps1 --repo . --junit reports\junit.xml [more args]
# Exit: 0 verified, 1 failed, 2 usage error.
$ErrorActionPreference = "Stop"
$python = if ($env:PYTHON) { $env:PYTHON } elseif (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
$pyArgs = @()
if ($python -eq "py") { $pyArgs += "-3" }
& $python @pyArgs (Join-Path $PSScriptRoot "verify_frozen_snapshot.py") @args
exit $LASTEXITCODE
