param(
  [string] $Unity = 'C:/Users/ianmy/Unity/Hub/Editor/6000.6.8f1/Editor/Unity.exe',
  [string] $Version = '6000.6.8f1',
  [string] $URP = '17.6.0',
  [string] $ScratchProject
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../unity')).Path.Replace('\','/')
$proof = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../artifacts/unity'))
$temporary = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$project = if ($ScratchProject) { [IO.Path]::GetFullPath($ScratchProject) } else { Join-Path $temporary ('TrollOS-Gore-' + [Guid]::NewGuid().ToString('N')) }
if ([IO.Path]::GetDirectoryName($project.TrimEnd('\','/')) -ne $temporary.TrimEnd('\','/') -or
    [IO.Path]::GetFileName($project.TrimEnd('\','/')) -notmatch '^TrollOS-Gore-[a-f0-9]{32}$') {
  throw 'Unity gore verification requires its isolated TrollOS-Gore scratch project.'
}
foreach ($folder in @($proof, (Join-Path $project 'Assets'), (Join-Path $project 'Packages'), (Join-Path $project 'ProjectSettings'))) {
  New-Item -ItemType Directory -Path $folder -Force | Out-Null
}
$manifest = @{ dependencies = @{ 'com.unity.render-pipelines.universal' = $URP; 'com.trollos.gore' = "file:$source";
    'com.unity.modules.physics' = '1.0.0'; 'com.unity.modules.particlesystem' = '1.0.0' } }
$utf8 = [Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText((Join-Path $project 'Packages/manifest.json'),($manifest | ConvertTo-Json -Depth 4),$utf8)
[IO.File]::WriteAllText((Join-Path $project 'ProjectSettings/ProjectVersion.txt'),"m_EditorVersion: $Version",$utf8)
$env:TROLL_GORE_PROOF = $proof
$log = Join-Path $proof 'unity-gore.log'
Write-Output "Isolated Unity project $project"
$command = @('-batchmode','-projectPath',('"' + $project + '"'),'-force-d3d11','-logFile',('"' + $log + '"'),
    '-executeMethod','TrollOS.Gore.Editor.GoreSmoke.Run')
$process = Start-Process -FilePath $Unity -ArgumentList $command -WindowStyle Hidden -PassThru -Wait
if ($process.ExitCode -ne 0) {
  Get-Content -LiteralPath $log -Tail 75
  exit $process.ExitCode
}
Get-Content -LiteralPath (Join-Path $proof 'unity-gore.json')
