param([switch]$RelayTrial)
# Local emulator only. Generate a disposable self-signed certificate, never a release key.
$ErrorActionPreference = 'Stop'
$jdk = 'D:/Tools/android-dance/jdk-17.0.20.1+1/bin'
$signer = 'D:/Tools/Android/build-tools/36.0.0/lib/apksigner.jar'
$log = @(& "$PSScriptRoot/build-offline.ps1" -RelayTrial:$RelayTrial)
$unsigned = $log[-1]
$log | Write-Output
$out = Split-Path -Parent $unsigned
$keystore = Join-Path $out 'disposable.p12'
$signed = Join-Path $out 'HIVE-W28-debug.apk'
if (Test-Path -LiteralPath $keystore) { throw 'Refusing an existing key' }
$env:HX_LOCAL_TEMP_KEY_PASSWORD = [guid]::NewGuid().ToString('N')
try {
    & "$jdk/keytool.exe" -genkeypair -storetype PKCS12 -keystore $keystore -alias 'hive-emulator' -keyalg RSA -keysize 2048 -validity 7 -dname 'CN=HIVE Disposable Emulator' -storepass:env HX_LOCAL_TEMP_KEY_PASSWORD -noprompt
    if ($LASTEXITCODE) { throw 'Disposable key generation failed' }
    & "$jdk/java.exe" -jar $signer sign --ks $keystore --ks-key-alias hive-emulator --ks-pass env:HX_LOCAL_TEMP_KEY_PASSWORD --out $signed $unsigned
    if ($LASTEXITCODE) { throw 'Debug signing failed' }
} finally {
    Remove-Item -LiteralPath Env:HX_LOCAL_TEMP_KEY_PASSWORD -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $keystore) { Remove-Item -LiteralPath $keystore -Force }
}
$proof = & "$jdk/java.exe" -jar $signer verify --verbose --print-certs $signed
if ($LASTEXITCODE -or !($proof -match 'Verified using v2 scheme .* true') -or !($proof -match 'Number of signers: 1')) {
    throw 'Signature verification failed'
}
$proof | Set-Content "$out/verification.txt" -Encoding ascii
Write-Output $signed
(Get-FileHash -LiteralPath $signed -Algorithm SHA256).Hash
