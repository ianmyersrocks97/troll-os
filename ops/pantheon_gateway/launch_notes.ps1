param([ValidatePattern('^gw[0-9]{1,2}$')][string]$Trial='gw7')
$ErrorActionPreference='Stop'
if ((Get-Location).Path -ne 'D:\hive-work\pantheon-gates') { throw 'Wrong checkout' }
$revision=git rev-parse HEAD
if ($LASTEXITCODE -or $revision -cnotmatch '^[0-9a-f]{40}$') { throw 'Missing revision' }
$state=git status --porcelain -- os-image/scripts ops/pantheon_gateway
if ($LASTEXITCODE -or $state) { throw 'Dirty launch inputs' }
if ((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory -lt 16777216 -or (Get-PSDrive D).Free -lt 157000000000) { throw 'Insufficient RAM or storage' }
$media='/mnt/d/hive-work/hexgenie-tasks/a2'
$payload='92d67e53beea1b08951d8954061d9813f2bbd01807d663abeadb1aa826b25b34'
$model='14b98ff23dbc977cfb06a845235c267a9212ac48ad681b1de831c90a671c749b'
& D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB ops/pantheon_gateway/notes_policy.py | Out-Null
if ($LASTEXITCODE) { throw 'Policy refused' }
Push-Location D:/hive-work/hexgenie-tasks/a2/14
try {
    wsl -d hexgenie -u hexgenie --exec systemd-run --user --scope --quiet -p MemoryMax=8G -p CPUQuota=200% python3 -IB /mnt/d/hive-work/pantheon-gates/os-image/scripts/a2_boot.py $revision clean $Trial "$media/integration/artifacts/pantheon-gateway/gw7.tar" $payload --nanbeige "$media/05/artifacts/nanbeige.raw" $model
    if ($LASTEXITCODE) { throw 'Guest trial failed' }
} finally { Pop-Location }
