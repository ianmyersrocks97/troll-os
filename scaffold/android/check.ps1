$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$out = Join-Path $root 'artifacts/jvm10'
New-Item -ItemType Directory -Force -Path $out | Out-Null
# Freeze the reviewed synthetic Windows record. Never package raw notes, logs or paths.
$source = Join-Path $root 'receipts/W28-pantheon.json'
$pin = '564a98d5361b5c6daf8c4772e230122c342020a85722c2e5a57617669b7993bd'
if (!(Test-Path -LiteralPath $source)) { $source = Join-Path $root 'scaffold/creative/w28-event.json' }
# Git may normalize LF to CRLF. Hash and parse exactly the same canonical bytes.
$text = [IO.File]::ReadAllText($source).Replace("`r`n", "`n")
$sha = [Security.Cryptography.SHA256]::Create()
try { $actual = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($text))).Replace('-', '') }
finally { $sha.Dispose() }
if ($actual -ne $pin) { throw 'W28 review required' }
$row = $text | ConvertFrom-Json
if ($row.ledger -cne 'W28-NOTES' -or $row.state -cne 'ACCEPTED' -or $row.checkpoint -cne 'committed' -or
    $row.verified_checklists -ne 1 -or $row.duplicate_effects -ne 0 -or $row.wrong_target_effects -ne 0 -or
    $row.job -cnotmatch '^wo-[a-f0-9]{16}$' -or $row.artifact -cnotmatch '^[a-f0-9]{64}$' -or
    $row.withdrawn_after_test -ne $true) { throw 'Unexpected W28 record' }
$generated = @"
package org.hexgenie.hive;
final class W28Receipt {
    static final String JOB = "$($row.job)";
    static final String RESULT = "$($row.artifact)";
}
"@
$generated | Set-Content "$out/W28Receipt.java" -Encoding ascii
$platform = 'D:/Tools/Android/platforms/android-35/android.jar'
$compiler = "$env:JAVA_HOME/bin/javac.exe"
& $compiler '-J-XX:-UsePerfData' "-J-Djava.io.tmpdir=$out" -proc:none --release 8 -classpath $platform -d $out "$PSScriptRoot/HandoffClient.java" "$PSScriptRoot/AndroidJournal.java" "$PSScriptRoot/OfflineDemo.java" "$PSScriptRoot/PairedReceipt.java" "$PSScriptRoot/HandoffActivity.java" "$out/W28Receipt.java"
if ($LASTEXITCODE) { throw 'API 35 compilation failed' }
& $compiler '-J-XX:-UsePerfData' "-J-Djava.io.tmpdir=$out" -proc:none --release 8 -cp $out -d $out "$PSScriptRoot/HandoffClientTest.java"
if ($LASTEXITCODE) { throw 'JVM compilation failed' }
& "$env:JAVA_HOME/bin/java.exe" '-XX:-UsePerfData' "-Djava.io.tmpdir=$out" -cp $out org.hexgenie.hive.HandoffClientTest
if ($LASTEXITCODE) { throw 'JVM test failed' }
