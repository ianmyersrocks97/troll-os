# W14 offline development only. Run in the track 14 worktree.
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z]+[0-9]{1,2}$')][string]$Trial,
    [string]$Payload,
    [string]$Sha256,
    [switch]$Sandbox,
    [switch]$UserService,
    [switch]$AuditCarrier,
    [switch]$StageOverlay,
    [string]$Model,
    [string]$ModelSha256
)
$ErrorActionPreference = 'Stop'
if ((Get-Location).Path -ne 'D:\hive-work\hexgenie-tasks\a2\14') { throw 'Unexpected worktree' }
$limit = 'MemoryMax=4G'
$revision = (git --no-optional-locks rev-parse HEAD)
if ($LASTEXITCODE -or $revision -cnotmatch '^[0-9a-f]{40}$') { throw 'Missing head' }
$state = git --no-optional-locks status --porcelain -- os-image/scripts
if ($LASTEXITCODE) { throw 'Git status failed' }
$clean = if ($state) {'dirty'} else {'clean'}
$guestArgs = @($revision,$clean,$Trial)
if ($Payload) {
    if ($Sha256 -cnotmatch '^[a-f0-9]{64}$') { throw 'Payload pin required' }
    $guestArgs += @($Payload,$Sha256)
    if ($UserService -and $Sandbox) { throw 'Choose one isolated profile' }
    if ($Sandbox) { $guestArgs += '--sandbox' }
    if ($UserService) { $guestArgs += '--t3-user' }
    if ($StageOverlay) {
        if ($Sandbox -or $UserService -or $Model -or $ModelSha256 -or $AuditCarrier) { throw 'Conflicting staging profile' }
        $guestArgs += '--stage-overlay'
    }
    if ($AuditCarrier) {
        if ($Sandbox -or $UserService -or $Model -or $ModelSha256) { throw 'Conflicting carrier profile' }
        $guestArgs += '--audit-carrier'
    }
    if ($Model) {
        if ($UserService -or $Sandbox -or $ModelSha256 -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid model diagnostic' }
        $limit = 'MemoryMax=8G'
        $guestArgs += @('--nanbeige',$Model,$ModelSha256)
    }
} elseif ($StageOverlay -or $AuditCarrier -or $UserService -or $Sandbox -or $Sha256 -or $Model -or $ModelSha256) { throw 'Missing payload' }
if ((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory -lt 16777216 -or (Get-PSDrive D).Free -lt 157000000000) { throw 'Insufficient RAM or storage' }
wsl -d hexgenie -u hexgenie --exec systemd-run --user --scope --quiet -p $limit -p CPUQuota=200% python3 -IB os-image/scripts/a2_boot.py @guestArgs
exit $LASTEXITCODE
