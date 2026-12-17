# Only the current Windows account can read the local test signing identity.
$ErrorActionPreference = 'Stop'
$path = 'D:\hive-work\genesis-checks-1217\android'
$owner = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
foreach ($directory in 'D:\hive-work', 'D:\hive-work\genesis-checks-1217') {
    $item = Get-Item -LiteralPath $directory -Force
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Expected a real local scratch parent'
    }
}
if (-not (Test-Path -LiteralPath $path)) {
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($owner)
    $acl.SetAccessRuleProtection($true, $false)
    $rule = [Security.AccessControl.FileSystemAccessRule]::new($owner, 'FullControl',
        'ContainerInherit, ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
    [void][IO.Directory]::CreateDirectory($path, $acl)
}
foreach ($name in '', 'local-test.p12', 'local-test.password', 'test-cert.sha256') {
    $target = if ($name) { Join-Path $path $name } else { $path }
    if (-not (Test-Path -LiteralPath $target)) { continue }
    $item = Get-Item -LiteralPath $target -Force
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.PSIsContainer -ne (-not $name)) {
        throw 'Unexpected link or wrong scratch entry type'
    }
    $access = Get-Acl -LiteralPath $target
    $rules = $access.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
    if ($access.GetOwner([Security.Principal.SecurityIdentifier]) -ne $owner -or
        (-not $name -and -not $access.AreAccessRulesProtected) -or
        $rules.Count -ne 1 -or $rules[0].IdentityReference -ne $owner -or
        $rules[0].AccessControlType -ne 'Allow' -or $rules[0].FileSystemRights -ne 'FullControl') {
        throw 'Refusing an unrecognized or shared test-signing location'
    }
}
Write-Output 'PASS restricted Android scratch'
