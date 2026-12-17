param([switch]$RelayTrial)
# Unsigned offline fixture. No Gradle, downloads, device access or release keys.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$tools = 'D:/Tools/Android/build-tools/36.0.0'
$platform = 'D:/Tools/Android/platforms/android-35/android.jar'
$out = Join-Path $root ('artifacts/android-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path "$out/dex" | Out-Null
& "$PSScriptRoot/check.ps1"
$manifest = "$PSScriptRoot/AndroidManifest.xml"
$package = "org.hexgenie.hive.offline"
$activity = "org.hexgenie.hive.HandoffActivity"
if ($RelayTrial) {
    $package = "org.hexgenie.hive.relaytrial"
    $activity = "org.hexgenie.hive.RelayTrial"
    $xml = [IO.File]::ReadAllText($manifest).Replace('org.hexgenie.hive.offline',$package).Replace('org.hexgenie.hive.HandoffActivity',$activity).Replace('HIVE Offline','HIVE Relay Trial')
    $manifest = "$out/AndroidManifest.xml"
    [IO.File]::WriteAllText($manifest,$xml)
    & "$env:JAVA_HOME/bin/javac.exe" '-J-XX:-UsePerfData' "-J-Djava.io.tmpdir=$out" -proc:none --release 8 -classpath "$platform;$root/artifacts/jvm10" -d "$root/artifacts/jvm10" "$PSScriptRoot/RelayTrial.java"
    if ($LASTEXITCODE) { throw 'Relay trial compilation failed' }
}
$classes = @(Get-ChildItem "$root/artifacts/jvm10/org/hexgenie/hive" -Filter '*.class' |
    Where-Object { $_.Name -match '^(HandoffActivity|AndroidJournal|OfflineDemo|HandoffClient|PairedReceipt)(\$Journal)?\.class$' } |
    Select-Object -ExpandProperty FullName)
if ($RelayTrial) { $classes += "$root/artifacts/jvm10/org/hexgenie/hive/RelayTrial.class" }
if ($classes.Count -ne (6 + [int]$RelayTrial.IsPresent)) { throw 'Unexpected production classes' }
& "$env:JAVA_HOME/bin/java.exe" '-XX:-UsePerfData' "-Djava.io.tmpdir=$out" -cp "$tools/lib/d8.jar" com.android.tools.r8.D8 --release --min-api 26 --lib $platform --output "$out/dex" @classes
if ($LASTEXITCODE) { throw 'D8 failed' }
& "$tools/aapt2.exe" link -I $platform --manifest $manifest -o "$out/base.apk"
if ($LASTEXITCODE) { throw 'Manifest link failed' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open("$out/base.apk", 'Update')
try {
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, "$out/dex/classes.dex", 'classes.dex') | Out-Null
} finally { $zip.Dispose() }
$apk = "$out/HIVE-offline-unsigned.apk"
& "$tools/zipalign.exe" -p 4 "$out/base.apk" $apk
if ($LASTEXITCODE) { throw 'Alignment failed' }
& "$tools/zipalign.exe" -c -p 4 $apk
if ($LASTEXITCODE) { throw 'Alignment verification failed' }
$info = & "$tools/aapt2.exe" dump badging $apk
if ($LASTEXITCODE -or !($info -match "^package: name='$package'") -or
    !($info -match "^launchable-activity: name='$activity'") -or
    ($info -match 'uses-permission')) { throw 'Unexpected APK identity, launcher or permissions' }
$info | Set-Content "$out/badging.txt" -Encoding ascii
Write-Output $apk
