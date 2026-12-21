# Atomic promotion (Windows entry point). Refuses unless verification passes.
#   .\promotion\atomic_promote.ps1 --repo . --junit reports\junit.xml --target-ref refs/heads/promoted
$ErrorActionPreference = "Stop"
$python = if ($env:PYTHON) { $env:PYTHON } elseif (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
$pyArgs = @()
if ($python -eq "py") { $pyArgs += "-3" }
& $python @pyArgs (Join-Path $PSScriptRoot "atomic_promote.py") @args
exit $LASTEXITCODE
