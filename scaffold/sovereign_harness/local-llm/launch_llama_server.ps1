# Launch llama-server for the sovereign local fallback on Windows. Loopback only.
# Never downloads weights; refuses to start if the model file is missing.
[CmdletBinding()]
param(
    [string]$Model = $env:LLAMA_MODEL,
    [string]$Bin = $(if ($env:LLAMA_SERVER_BIN) { $env:LLAMA_SERVER_BIN } else { "llama-server.exe" }),
    [ValidateRange(512, 262144)][int]$CtxSize = 8192
)
$ErrorActionPreference = "Stop"
# HIVE guard: :8081 is Strata's seat and llama-swap owns :8080. Never start this by accident inside HIVE.
if ($env:HIVE_ALLOW_ADHOC_MODEL_SERVER -ne "1") {
    Write-Error "REFUSED: ad-hoc model server (binds :8081 = Strata). Set HIVE_ALLOW_ADHOC_MODEL_SERVER=1 only if you mean it."
    exit 4
}
if (-not $Model) { $Model = Join-Path $PSScriptRoot "models\model.gguf" }
$HostAddr = "127.0.0.1"
$Port = 8081

if (-not (Test-Path -LiteralPath $Model -PathType Leaf)) {
    Write-Error "SKIP: model not found at $Model (place a vetted GGUF there or set LLAMA_MODEL)"
    exit 3
}
$cmd = Get-Command $Bin -ErrorAction SilentlyContinue
if (-not $cmd) {
    Write-Error "SKIP: llama-server binary not found ($Bin); set LLAMA_SERVER_BIN"
    exit 3
}
Write-Host "starting llama-server on http://${HostAddr}:${Port} with $Model"
& $cmd.Source -m $Model --host $HostAddr --port $Port --ctx-size $CtxSize --jinja
exit $LASTEXITCODE
