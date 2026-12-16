$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$out = Join-Path $root 'artifacts/jvm10'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$platform = 'D:/Tools/Android/platforms/android-35/android.jar'
$compiler = "$env:JAVA_HOME/bin/javac.exe"
& $compiler '-J-XX:-UsePerfData' "-J-Djava.io.tmpdir=$out" -proc:none -source 8 -target 8 -bootclasspath $platform -d $out "$PSScriptRoot/HandoffClient.java" "$PSScriptRoot/AndroidJournal.java"
if ($LASTEXITCODE) { throw 'API 35 compilation failed' }
& $compiler '-J-XX:-UsePerfData' "-J-Djava.io.tmpdir=$out" -proc:none --release 8 -cp $out -d $out "$PSScriptRoot/HandoffClientTest.java"
if ($LASTEXITCODE) { throw 'JVM compilation failed' }
& "$env:JAVA_HOME/bin/java.exe" '-XX:-UsePerfData' "-Djava.io.tmpdir=$out" -cp $out org.hexgenie.hive.HandoffClientTest
if ($LASTEXITCODE) { throw 'JVM test failed' }
