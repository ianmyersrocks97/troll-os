# Thin wrapper: all the work is in setup_env.py. Pass --check to change nothing.
$ErrorActionPreference = 'Stop'
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" "$PSScriptRoot\setup_env.py" @args
exit $LASTEXITCODE
