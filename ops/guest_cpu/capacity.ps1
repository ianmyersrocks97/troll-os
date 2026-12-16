# Read-only capacity sample. Collect only model host and OBS process identities.
$ErrorActionPreference = 'Stop'
$device = @(nvidia-smi --query-gpu=index,memory.total,memory.free,temperature.gpu --format=csv,noheader,nounits)
if ($LASTEXITCODE -or $device.Count -ne 1 -or $device[0] -notmatch '^0, (\d+), (\d+), (\d+)$') {
    throw 'No unambiguous single-device telemetry'
}
$total = [int]$Matches[1]
$free = [int]$Matches[2]
$temp = [int]$Matches[3]
$owners = @(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)
if ($LASTEXITCODE) { throw 'No owner evidence' }
$apps = @(Get-Process -Name 'llama-server','obs64','LM Studio' -ErrorAction SilentlyContinue |
    Select-Object Id,Name,@{n='gpu_listed';e={$owners -contains [string]$_.Id}})
[ordered]@{
    utc=[DateTime]::UtcNow.ToString('o')
    total_mib=$total
    free_mib=$free
    temp_c=$temp
    free_ram_mib=[math]::Floor((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)
    free_bytes_c=(Get-PSDrive C).Free
    free_bytes_d=(Get-PSDrive D).Free
    processes=$apps
    obs_open=(@($apps | Where-Object Name -eq 'obs64').Count -gt 0)
    lease_held=$false
    unallocated_mib=$null
    peak_mib=$null
    model_residency=$null
    obs_recording=$null
} | ConvertTo-Json -Depth 4
