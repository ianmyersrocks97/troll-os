# Read-only Windows fallback inventory for this workstation. No settings, logins or vault files.
# Pin known program paths only. Never run installer/uninstaller command lines from the registry.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Use the Windows controller' }
$began = [DateTimeOffset]::UtcNow.ToString('o')
$programs = $env:ProgramFiles
$local = $env:LOCALAPPDATA
$apps = Join-Path $local 'Programs'
$editors = Join-Path $HOME 'Unity\Hub\Editor'
$media = Join-Path $local 'Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin'
$py = Join-Path $apps 'Python\Python311\Lib\site-packages'
$docs = [Environment]::GetFolderPath('MyDocuments')
$desk = [Environment]::GetFolderPath('DesktopDirectory')
$obsidian = Join-Path $docs 'Obsidian\Obsidian.exe'

function Test-FixedVolumeFile([string]$File) {
    if ($File -notmatch '^[A-Za-z]:[\\/]') { return $false }
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($File))
    return $drive.DriveType -eq [IO.DriveType]::Fixed -and [IO.File]::Exists($File)
}

function Read-StudioBinary([string]$Product, [string]$Part, [string]$File) {
    $row = [ordered]@{product=$Product; role=$Part; file=[IO.Path]::GetFileName($File); present=$false}
    if (-not (Test-FixedVolumeFile $File)) { return [pscustomobject]$row }
    $row.present = $true
    $item = Get-Item -LiteralPath $File -Force
    $row.bytes = $item.Length
    $row.provider_metadata = [bool]([int]$item.Attributes -band 0x400)
    # Do not hydrate an offline / recall-on-open / recall-on-data-access file.
    $composeLinks = @("$programs\Docker\cli-plugins\docker-compose.exe","$programs\Docker\Docker\resources\bin\docker-compose.exe")
    $knownLink = ($Product -eq 'Docker' -and $Part -eq 'Compose' -and $item.LinkType -eq 'HardLink' -and
        (-not $row.provider_metadata) -and @($item.Target).Count -eq $composeLinks.Count -and
        -not (Compare-Object -ReferenceObject $composeLinks -DifferenceObject @($item.Target)))
    if ($knownLink) { $row.shared_compose_binary = $true }
    if (([int]$item.Attributes -band 0x441000) -or (($item.LinkType -or $item.Target) -and -not $knownLink)) {
        $row.skipped = 'Recall or link'
        return [pscustomobject]$row
    }
    if ($item.Extension -in @('.exe','.dll','.pyd')) {
        $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($item.FullName).ProductVersion
        if ($version -match '^\d[\w.+() ,/-]{0,72}$') { $row.version = $version }
    }
    $row.sha256 = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $now = Get-Item -LiteralPath $File -Force
    if ($now.Length -ne $row.bytes -or $now.LastWriteTimeUtc -ne $item.LastWriteTimeUtc) {
        throw ('Changed during inspection: '+$Product+' '+$Part)
    }
    return [pscustomobject]$row
}

$items = @(
    Read-StudioBinary 'T3 Code' 'Desktop' "$apps\t3code\T3 Code (Beta).exe"
    Read-StudioBinary 'T3 Code' 'Server' "$apps\t3code\resources\server.asar"
    Read-StudioBinary 'T3 Code' 'CLI shim' "$HOME\.t3\bin\t3.cmd"
    Read-StudioBinary 'Tailscale' 'CLI' "$programs\Tailscale\tailscale.exe"
    Read-StudioBinary 'Tailscale' 'Service' "$programs\Tailscale\tailscaled.exe"
    Read-StudioBinary 'Obsidian' 'Start menu target' $obsidian
    Read-StudioBinary 'Obsidian' 'Shell' "$docs\Obsidian\resources\app.asar"
    Read-StudioBinary 'Obsidian' 'App' "$docs\Obsidian\resources\obsidian.asar"
    Read-StudioBinary 'OBS Studio' 'Desktop' "$programs\obs-studio\bin\64bit\obs64.exe"
    Read-StudioBinary 'OBS Studio' 'Engine' "$programs\obs-studio\bin\64bit\obs.dll"
    Read-StudioBinary 'OBS Studio' 'Encoder plugin' "$programs\obs-studio\obs-plugins\64bit\obs-nvenc.dll"
    Read-StudioBinary 'Resolve' 'Desktop' "$programs\Blackmagic Design\DaVinci Resolve\Resolve.exe"
    Read-StudioBinary 'Resolve' 'CUDA runtime' "$programs\Blackmagic Design\DaVinci Resolve\cudart64_12.dll"
    Read-StudioBinary 'Resolve' 'GPU detect' "$programs\Blackmagic Design\DaVinci Resolve\gpudetect.dll"
    Read-StudioBinary 'Resolve' 'Fusion' "$programs\Blackmagic Design\DaVinci Resolve\fusionsystem.dll"
    Read-StudioBinary 'Docker' 'Desktop' "$programs\Docker\Docker\Docker Desktop.exe"
    Read-StudioBinary 'Docker' 'CLI' "$programs\Docker\Docker\resources\bin\docker.exe"
    Read-StudioBinary 'Docker' 'Compose' "$programs\Docker\Docker\resources\cli-plugins\docker-compose.exe"
    Read-StudioBinary 'FFmpeg' 'CLI' "$media\ffmpeg.exe"
    Read-StudioBinary 'FFmpeg' 'Probe' "$media\ffprobe.exe"
    Read-StudioBinary 'Blender' 'Desktop' "$programs\Blender Foundation\Blender 4.5\blender.exe"
    foreach ($v in @('2022.3.62f3','6000.6.8f1')) {
        Read-StudioBinary "Unity $v" 'Editor' "$editors\$v\Editor\Unity.exe"
        Read-StudioBinary "Unity $v" 'Assembly' "$editors\$v\Editor\Data\Managed\UnityEditor.dll"
    }
    Read-StudioBinary 'Unity 6000.6.8f1' 'Core library' "$editors\6000.6.8f1\Editor\Unity.dll"
    Read-StudioBinary 'LM Studio' 'Desktop' "$apps\LM Studio\LM Studio.exe"
    Read-StudioBinary 'LM Studio' 'App metadata' "$apps\LM Studio\resources\app\package.json"
    Read-StudioBinary 'LM Studio' 'CLI' "$HOME\.lmstudio\bin\lms.exe"
    Read-StudioBinary 'Ollama' 'CLI' "$apps\Ollama\ollama.exe"
    Read-StudioBinary 'faster-whisper' 'Transcription module' "$py\faster_whisper\transcribe.py"
    Read-StudioBinary 'faster-whisper' 'CTranslate2 extension' "$py\ctranslate2\_ext.cp311-win_amd64.pyd"
)

$protocol = (Get-Item -LiteralPath 'Registry::HKEY_CLASSES_ROOT\obsidian\shell\open\command' -ErrorAction SilentlyContinue)
$opener = if ($protocol) { [string]$protocol.GetValue('') } else { '' }
$uninstall = @(Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
    Where-Object { $_.PSObject.Properties.Name -contains 'DisplayName' -and $_.DisplayName -eq 'Obsidian' })
$icon = if ($uninstall.Count -eq 1) { ($uninstall[0].DisplayIcon -replace ',[0-9-]+$','').Trim('"') } else { '' }
$start = Join-Path ([Environment]::GetFolderPath('Programs')) 'Obsidian.lnk'
$startTarget = ''
if ((Test-FixedVolumeFile $start) -and -not ([int][IO.File]::GetAttributes($start) -band 0x441000)) {
    $ws = New-Object -ComObject WScript.Shell
    $startTarget = $ws.CreateShortcut($start).TargetPath
}
[ordered]@{
    began=$began; ended=[DateTimeOffset]::UtcNow.ToString('o')
    script_sha256=(Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash.ToLowerInvariant()
    files=$items
    obsidian=@{
        icon_matches_shortcut=($icon -and $icon -eq $startTarget)
        icon_under_desktop=($icon -eq (Join-Path $desk 'Obsidian\Obsidian.exe'))
        uninstall_icon_target_present=(Test-FixedVolumeFile $icon)
        start_points_to_documents=($startTarget -eq $obsidian)
        protocol_points_to_same_exe=$opener.StartsWith(('"' + $obsidian + '" '),[StringComparison]::OrdinalIgnoreCase)
        app_location_exists=(Test-FixedVolumeFile $obsidian)
    }
    scope='Selected fixed program files on this Windows installation. No program launched. No data, configuration or licensing pass. Digests identify the observed files and do not authenticate a vendor.'
} | ConvertTo-Json -Depth 5
