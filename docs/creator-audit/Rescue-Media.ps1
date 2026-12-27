# Local, unprivileged Windows rescue for a verified copy of a single-video recording.
# No HIVE, GUI, Python, network, model or GPU required. Test patterns are included separately.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SourceCopy,
    [Parameter(Mandatory)][string]$OutputFolder,
    [Parameter(Mandatory)][ValidateSet('Review','PCM','HQX')][string]$Mode,
    [ValidateRange(0, 31)][int]$ProgramTrack,
    [ValidateRange(0, 86400)][int]$StartSeconds = 0,
    [ValidateRange(1, 3600)][int]$LengthSeconds = 15
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($Mode -eq 'Review' -and !$PSBoundParameters.ContainsKey('ProgramTrack')) {
    throw 'Specify the zero-based program audio track. Avoid exposing isolated microphones.'
}
if ($Mode -ne 'Review' -and ($PSBoundParameters.ContainsKey('StartSeconds') -or
    $PSBoundParameters.ContainsKey('LengthSeconds') -or $PSBoundParameters.ContainsKey('ProgramTrack'))) {
    throw 'Only Review takes a time selection and one program track. PCM and HQX preserve all audio.'
}
foreach ($Name in @($SourceCopy,$OutputFolder)) {
    if ($Name -notmatch '^[cCdD]:[\\/]' -or $Name.Substring(2).Contains(':')) {
        throw 'Provide full local C or D drive paths, without streams or URLs.'
    }
}
$Source = Get-Item -LiteralPath $SourceCopy
$Folder = Get-Item -LiteralPath $OutputFolder
if ($Source.PSIsContainer -or !$Folder.PSIsContainer -or $Source.Extension -notin @('.mp4','.mkv','.mov') -or
    ($Source.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    ($Folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Use a plain local MP4, MKV or MOV copy and an existing output folder.'
}
$Bin = Join-Path $env:LOCALAPPDATA 'Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin'
$FF = Join-Path $Bin 'ffmpeg.exe'
$Probe = Join-Path $Bin 'ffprobe.exe'
if ((Get-FileHash -LiteralPath $FF -Algorithm SHA256).Hash -ne
    '05F4251BCE9293C2AB492CB17CA7724A0FFD0D06C881BA2EE83B82A89C2FC740' -or
    (Get-FileHash -LiteralPath $Probe -Algorithm SHA256).Hash -ne
    '51E0780CD881F83749B029ED716CBB841C2EAC6289F418050F2F2961B158896B') {
    throw 'The audited FFmpeg 9.0 tools changed. Requalify before processing media.'
}
$InputOptions = @('-protocol_whitelist','file','-format_whitelist','mov,mp4,m4a,3gp,3g2,mj2,matroska,webm')
function Read-RescueMediaInfo([string]$FileName, [switch]$Count) {
    $Extra = @()
    if ($Count) { $Extra = @('-count_frames') }
    $Lines = & $Probe -v error @InputOptions @Extra -show_entries 'stream=codec_type,codec_name,nb_read_frames,pix_fmt,sample_rate' -of json $FileName
    if ($LASTEXITCODE) { throw 'Unable to inspect streams' }
    return ($Lines -join [Environment]::NewLine | ConvertFrom-Json)
}
$Original = (Get-FileHash -LiteralPath $Source.FullName -Algorithm SHA256).Hash
$Streams = Read-RescueMediaInfo $Source.FullName
$Videos = @($Streams.streams | Where-Object codec_type -eq 'video')
$Audio = @($Streams.streams | Where-Object codec_type -eq 'audio')
if ($Videos.Count -ne 1 -or !$Audio.Count -or ($Mode -eq 'Review' -and $ProgramTrack -ge $Audio.Count)) {
    throw 'Require one video stream, existing audio and a valid selected program track.'
}
$ArgsIn = @('-nostdin','-n','-v','error','-xerror','-hwaccel','none','-threads','2') + $InputOptions
$Suffix = '.mov'
$Expected = $Audio.Count
$AudioCodec = 'pcm_s24le'
$ArgsOut = @('-map','0:v:0','-map','0:a','-c:a',$AudioCodec,'-ar','48000')
if ($Mode -eq 'Review') {
    $Suffix = '.mp4'
    $Expected = 1
    $AudioCodec = 'aac'
    $ArgsIn += @('-ss',[string]$StartSeconds)
    $ArgsOut = @('-t',[string]$LengthSeconds,'-map','0:v:0','-map',"0:a:$ProgramTrack",'-c:v','libx264',
        '-threads','2','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-ar','48000',
        '-b:a','192k','-movflags','+faststart')
} elseif ($Mode -eq 'PCM') {
    $ArgsOut += @('-c:v','copy')
} else {
    $ArgsOut += @('-c:v','dnxhd','-profile:v','dnxhr_hqx','-pix_fmt','yuv422p10le','-threads','2')
}
$Dest = Join-Path $Folder.FullName ('rescue-' + $Mode + '-' + [guid]::NewGuid().ToString('N') + $Suffix)
& $FF @ArgsIn -i $Source.FullName @ArgsOut -map_metadata -1 -map_chapters -1 $Dest
if ($LASTEXITCODE) { throw 'Transcode failed. Quarantine any partial output.' }
$Info = Read-RescueMediaInfo $Dest -Count
$Picture = @($Info.streams | Where-Object codec_type -eq 'video')
$Sound = @($Info.streams | Where-Object codec_type -eq 'audio')
if ($Picture.Count -ne 1 -or [long]$Picture[0].nb_read_frames -lt 1 -or $Sound.Count -ne $Expected -or
    @($Sound | Where-Object { $_.codec_name -ne $AudioCodec -or $_.sample_rate -ne '48000' -or [long]$_.nb_read_frames -lt 1 }).Count) {
    throw 'Unexpected stream layout or missing frames. Do not use the output.'
}
if (($Mode -eq 'Review' -and $Picture[0].codec_name -ne 'h264') -or
    ($Mode -eq 'HQX' -and ($Picture[0].codec_name -ne 'dnxhd' -or $Picture[0].pix_fmt -ne 'yuv422p10le')) -or
    ($Mode -eq 'PCM' -and $Picture[0].codec_name -ne $Videos[0].codec_name)) {
    throw 'Unexpected video encoding. Do not use the output.'
}
& $FF -nostdin -v error -xerror -threads 2 -i $Dest -map '0:v:0' -map '0:a' -f null -
if ($LASTEXITCODE) { throw 'Decode check failed. Do not use the output.' }
if ((Get-FileHash -LiteralPath $Source.FullName -Algorithm SHA256).Hash -ne $Original) {
    throw 'Source changed during processing. Inspect both files.'
}
[pscustomobject]@{
    Output = $Dest
    Mode = $Mode
    Video = $Picture[0].codec_name
    Frames = [long]$Picture[0].nb_read_frames
    Audio = $AudioCodec
    AudioTracks = $Sound.Count
    InputSHA256 = $Original
    OutputSHA256 = (Get-FileHash -LiteralPath $Dest -Algorithm SHA256).Hash
    VerifiedDecode = $true
}
