# Windows 11, read-only. Inspect only the studio USB product IDs and OBS registration.
# No device opens, DirectShow activation, driver changes or serial numbers in the output.
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-StudioFilterRegistration([ValidateSet(32,64)][int]$Bits) {
    $View = [Microsoft.Win32.RegistryView]("Registry" + $Bits)
    $Root = [Microsoft.Win32.RegistryKey]::OpenBaseKey('ClassesRoot',$View)
    $Category = 'CLSID\{860BB310-5D01-11D0-BD3B-00A0C911CE86}\Instance'
    $File = "C:\Program Files\obs-studio\data\obs-plugins\win-dshow\obs-virtualcam-module$Bits.dll"
    $Found = 0
    $Matched = 0
    $Instances = $null
    try {
        $Instances = $Root.OpenSubKey($Category,$false)
        if ($Instances) {
            foreach ($Key in $Instances.GetSubKeyNames()) {
                $Node = $Instances.OpenSubKey($Key,$false)
                if (!$Node) { continue }
                try {
                    if ($Node.GetValue('FriendlyName') -ne 'OBS Virtual Camera') { continue }
                    $Found++
                    $Class = $Node.GetValue('CLSID')
                    if ($Class -notmatch '^\{[0-9a-f-]{36}\}$') { continue }
                    $Server = $Root.OpenSubKey("CLSID\$Class\InprocServer32",$false)
                    if (!$Server) { continue }
                    try {
                        if ($Server.GetValue('') -eq $File) { $Matched++ }
                    } finally { $Server.Close() }
                } finally { $Node.Close() }
            }
        }
    } finally {
        if ($Instances) { $Instances.Close() }
        $Root.Close()
    }
    $HaveFile = Test-Path -LiteralPath $File -PathType Leaf
    [pscustomobject]@{
        Bits = $Bits
        FilterEntries = $Found
        ExpectedPaths = $Matched
        RegisteredAtExpectedPath = ($HaveFile -and $Found -eq 1 -and $Matched -eq 1)
        ModuleVersion = $(if ($HaveFile) { (Get-Item -LiteralPath $File).VersionInfo.FileVersion })
        ModuleSHA256 = $(if ($HaveFile) { (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash })
    }
}

$Products = @{
    'VID_046D&PID_094C' = 'Brio 100'
    'VID_046D&PID_085C' = 'C922'
    'VID_0FD9&PID_00AF' = 'Elgato 4K S'
    'VID_19F7&PID_0046' = 'Wireless ME RX'
}
$Keys = @('DEVPKEY_Device_LocationPaths','DEVPKEY_Device_Parent','DEVPKEY_Device_ContainerId')
$PathMatch = '^PCIROOT\([a-f0-9]+\)(#PCI\([a-f0-9]+\))+#USBROOT\(\d+\)(#USB\(\d+\))+(#USBMI\(\d+\))?$'
$Nodes = @(foreach ($Dev in Get-CimInstance -ClassName Win32_PnPEntity -Filter 'Present=true') {
    if ($Dev.DeviceID -notmatch '^USB\\(VID_[0-9a-f]{4}&PID_[0-9a-f]{4})(?:&MI_[0-9a-f]{2})?\\') { continue }
    $Product = $Matches[1].ToUpperInvariant()
    if (!$Products.ContainsKey($Product) -or $Dev.Service -notin @('usbccgp','usbvideo','usbaudio','usbaudio2')) { continue }
    $Props = @{}
    try {
        foreach ($K in Get-PnpDeviceProperty -InstanceId $Dev.DeviceID -KeyName $Keys -ErrorAction Stop) {
            $Props[$K.KeyName] = $K.Data
        }
    } catch { throw 'PnP property query failed. Check the connection and retry on the same Windows host.' }
    $Paths = @($Props[$Keys[0]] | Where-Object { $_ -match $PathMatch })
    # Composite functions can have alternative legacy paths. Use only the interface-specific path.
    if ($Dev.Service -eq 'usbccgp') {
        $Paths = @($Paths | Where-Object { $_ -notmatch '#USBMI\(' })
    } elseif ($Dev.DeviceID -match '&MI_([0-9a-f]{2})\\') {
        $Interface = [Convert]::ToInt32($Matches[1],16)
        $Paths = @($Paths | Where-Object { $_.EndsWith("#USBMI($Interface)") })
    } else { throw 'Missing function number.' }
    if ($Paths.Count -ne 1 -or !$Props[$Keys[1]] -or !$Props[$Keys[2]] -or [guid]$Props[$Keys[2]] -eq [guid]::Empty) {
        throw 'Cannot identify this device and physical port unambiguously.'
    }
    [pscustomobject]@{
        Id = $Dev.DeviceID
        Parent = $Props[$Keys[1]]
        Container = [guid]$Props[$Keys[2]]
        Product = $Product
        Path = $Paths[0]
        Role = $Dev.Service
        Healthy = ($null -ne $Dev.ConfigManagerErrorCode -and $Dev.ConfigManagerErrorCode -eq 0)
    }
})
$Units = @($Nodes | Where-Object Role -eq 'usbccgp' | Sort-Object Path)
$Functions = @($Nodes | Where-Object Role -ne 'usbccgp')
$DistinctPorts = @($Units | Group-Object Path).Count
$DistinctUnits = @($Units | Group-Object Container).Count
$Ports = @(foreach ($Unit in $Units) {
    $Links = @($Functions | Where-Object Parent -eq $Unit.Id)
    $Wrong = @($Links | Where-Object {
        $_.Product -ne $Unit.Product -or $_.Container -ne $Unit.Container -or
        ($_.Path -replace '#USBMI\(\d+\)$','') -ne $Unit.Path
    })
    if ($Wrong.Count) { throw 'USB function disagrees with its parent. Do not infer a physical routing map.' }
    [pscustomobject]@{
        Device = $Products[$Unit.Product]
        Product = $Unit.Product
        Location = $Unit.Path
        Video = @($Links | Where-Object Role -eq 'usbvideo').Count
        Audio = @($Links | Where-Object Role -in @('usbaudio','usbaudio2')).Count
        StatusOK = ($Unit.Healthy -and @($Links | Where-Object { !$_.Healthy }).Count -eq 0)
    }
})
$Orphans = @($Functions | Where-Object { $_.Parent -notin @($Units | ForEach-Object { $_.Id }) })
if ($Orphans.Count -or $DistinctPorts -ne $Units.Count -or $DistinctUnits -ne $Units.Count) {
    throw 'Missing or ambiguous USB parents. Check the physical connections and refresh the inventory.'
}
[pscustomobject]@{
    SampleUTC = [datetimeoffset]::UtcNow.ToString('o')
    DistinctContainers = $DistinctUnits
    DistinctPorts = $DistinctPorts
    AttachedFunctions = $Functions.Count
    Devices = $Ports
    DirectShow = @(Get-StudioFilterRegistration 64; Get-StudioFilterRegistration 32)
    Scope = 'Present target products and installed modules only. No device opened. No speed, frame, routing or microphone test.'
} | ConvertTo-Json -Depth 5
