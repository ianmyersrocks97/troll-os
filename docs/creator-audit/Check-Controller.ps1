# Windows PowerShell 5.1+ on the independent controller. Read-only. No HIVE, WSL or Python needed.
# The optional Pixel check matches existing transport, without logging IPs, requesting a login or pinging.
[CmdletBinding()]
param([switch]$CheckPixel)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-ControllerServiceState([string]$ServiceName) {
    try { (Get-Service -Name $ServiceName -ErrorAction Stop).Status.ToString() }
    catch { 'MissingOrUnreadable' }
}

function Read-ControllerTailnet {
    $File = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    $Client = New-Object System.Diagnostics.Process
    try {
        $Client.StartInfo.FileName = $File
        $Client.StartInfo.Arguments = 'status --json'
        $Client.StartInfo.UseShellExecute = $false
        $Client.StartInfo.CreateNoWindow = $true
        $Client.StartInfo.RedirectStandardOutput = $true
        $Client.StartInfo.RedirectStandardError = $true
        $Client.StartInfo.StandardOutputEncoding = [System.Text.Encoding]::UTF8
        if (!$Client.Start()) { return $null }
        $Read = $Client.StandardOutput.ReadToEndAsync()
        $Discard = $Client.StandardError.ReadToEndAsync()
        if (!$Client.WaitForExit(7000)) {
            # Only the short-lived status command created by this function.
            $Client.Kill()
            return $null
        }
        if ($Client.ExitCode -ne 0 -or !$Read.Wait(1000)) { return $null }
        return ($Read.Result | ConvertFrom-Json -ErrorAction Stop)
    } catch { return $null } finally { $Client.Dispose() }
}

function Read-ControllerPage {
    $Response = $null
    $Reader = $null
    try {
        $Request = [Net.HttpWebRequest]::Create('http://127.0.0.1:3773/')
        $Request.Proxy = $null
        $Request.Timeout = 4000
        $Request.ReadWriteTimeout = 4000
        $Request.KeepAlive = $false
        $Request.AllowAutoRedirect = $false
        $Request.UseDefaultCredentials = $false
        $Response = $Request.GetResponse()
        if ([int]$Response.StatusCode -ne 200) { return 'NoHTTP200' }
        $Reader = New-Object IO.StreamReader($Response.GetResponseStream())
        $Buffer = New-Object char[] 32768
        $Count = $Reader.ReadBlock($Buffer, 0, $Buffer.Length)
        $Body = [string]::new($Buffer,0,$Count)
        if ($Body -match '<html' -and $Body -match 'T3 Code') { return 'T3PageHTTP200' }
        return 'UnexpectedPage'
    } catch { return 'NoUsableResponse' }
    finally {
        if ($null -ne $Reader) { $Reader.Dispose() }
        if ($null -ne $Response) { $Response.Dispose() }
    }
}

$Report = [ordered]@{
    Utc = [DateTime]::UtcNow.ToString('o')
    DesktopListener = 'Unknown'
    AllIPv4Interfaces = $null
    Loopback = 'NotChecked'
    TailscaleService = Get-ControllerServiceState 'Tailscale'
    TailscaleBackend = 'Unknown'
    TailscaleOnline = $null
    SshService = Get-ControllerServiceState 'sshd'
    WslService = Get-ControllerServiceState 'WslService'
    PixelMatch = 'NotRequested'
    PixelOnline = $null
    PixelEstablishedToDesktop = $null
    Authentication = 'NotTested'
}
$Owner = $null
$Connections = @()
try {
    $Connections = @(Get-NetTCPConnection -LocalPort 3773 -ErrorAction Stop)
    $Binds = @($Connections | Where-Object { $_.State -eq 'Listen' -and $_.LocalAddress -in @('127.0.0.1','0.0.0.0') })
    $Report.AllIPv4Interfaces = @($Binds | Where-Object LocalAddress -eq '0.0.0.0').Count -gt 0
    if ($Binds.Count -eq 1) {
        $Exe = Join-Path $env:LOCALAPPDATA 'Programs\t3code\T3 Code (Beta).exe'
        $Process = Get-Process -Id $Binds[0].OwningProcess
        if ($Process.Path -eq $Exe) {
            $Owner = $Process.Id
            $Report.DesktopListener = 'ExpectedExecutablePath'
            $Report.Loopback = Read-ControllerPage
        } else { $Report.DesktopListener = 'DifferentOrUnreadableOwner' }
    } else { $Report.DesktopListener = 'MissingOrAmbiguousIPv4' }
} catch {
    $Report.DesktopListener = 'MissingOrUnreadable'
}
$Tail = $null
if ($Report.TailscaleService -eq 'Running') { $Tail = Read-ControllerTailnet }
if ($CheckPixel) { $Report.PixelMatch = 'Unknown' }
if ($null -ne $Tail) {
    try {
        $Report.TailscaleBackend = [string]$Tail.BackendState
        $Report.TailscaleOnline = [bool]$Tail.Self.Online
        if ($CheckPixel) {
            $MatchesFound = @($Tail.Peer.PSObject.Properties | ForEach-Object { $_.Value } |
                Where-Object { $_.OS -eq 'android' -and ($_.HostName -match 'pixel' -or $_.DNSName.Split('.')[0] -match 'pixel') })
            $Report.PixelMatch = if ($MatchesFound.Count -eq 1) { 'One' } else { 'MissingOrAmbiguous' }
            if ($MatchesFound.Count -eq 1) {
                $Report.PixelOnline = [bool]$MatchesFound[0].Online
                if ($null -ne $Owner) {
                    $Addresses = @($MatchesFound[0].TailscaleIPs)
                    $Report.PixelEstablishedToDesktop = @($Connections | Where-Object {
                        $_.OwningProcess -eq $Owner -and $_.State -eq 'Established' -and $_.RemoteAddress -in $Addresses
                    }).Count
                }
            }
        }
    } catch { $Report.TailscaleBackend = 'IncompleteStatus' }
}
[pscustomobject]$Report
