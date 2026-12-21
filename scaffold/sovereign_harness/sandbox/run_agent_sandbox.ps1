# Windows launcher for the agent sandbox.
#
# bubblewrap, Firecracker/KVM and bootc are Linux-only. On Windows this script
# picks the strongest isolation it can find:
#   1. Docker Desktop: container with no network, workspace mounted read-write,
#      harness mounted read-only, git shadowed by git_guard.py.
#   2. Otherwise it prints SKIP and exits 3 (use WSL2 + run_agent_sandbox.sh,
#      or Windows Sandbox, as described in sandbox/README.md).
#
#   .\sandbox\run_agent_sandbox.ps1 -Workspace D:\work\repo -Image python:3.12.8-slim-bookworm -- python -m pytest
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Workspace,
    [string]$Image = "python:3.12.8-slim-bookworm",
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Command
)
$ErrorActionPreference = "Stop"
if ($Image -match ":latest$" -or $Image -notmatch ":") {
    Write-Error "Image must use an explicit pinned tag (never :latest): $Image"
    exit 2
}
$ws = Resolve-Path -LiteralPath $Workspace -ErrorAction SilentlyContinue
if (-not $ws -or -not (Test-Path (Join-Path $ws ".git"))) {
    Write-Error "Workspace must be an existing git repository: $Workspace"
    exit 2
}
if ($Command.Count -gt 0 -and $Command[0] -eq "--") { $Command = $Command[1..($Command.Count - 1)] }
if ($Command.Count -eq 0) { Write-Error "No agent command given"; exit 2 }

$docker = Get-Command docker -ErrorAction SilentlyContinue
if (-not $docker) {
    Write-Host "SKIP: Docker not found. Use WSL2 with sandbox/run_agent_sandbox.sh (bwrap) or Windows Sandbox; see sandbox/README.md."
    exit 3
}
# The image must provide python3 and git at /usr/bin/git (build a pinned agent image).
$harness = Split-Path -Parent $PSScriptRoot
& docker run --rm --network none --read-only --tmpfs /tmp `
    --security-opt no-new-privileges:true --cap-drop ALL `
    -e HOME=/tmp -e GIT_GUARD_REAL_GIT=/usr/bin/git `
    -e PATH=/harness/sandbox/shim:/usr/local/bin:/usr/bin:/bin `
    -v "${ws}:/work" -v "${harness}:/harness:ro" -v "${ws}\.git\hooks:/work/.git/hooks:ro" `
    -w /work $Image @Command
exit $LASTEXITCODE
