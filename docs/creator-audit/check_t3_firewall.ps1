# Local, read-only T3 control-plane binding check for the installed Windows desktop.
# It emits scope categories only. Does not enumerate peers, change policy or test remote access.
$ErrorActionPreference='Stop'
$want=Join-Path $env:LOCALAPPDATA 'Programs/t3code/T3 Code (Beta).exe'
$listeners=@(Get-NetTCPConnection -State Listen -LocalPort 3773)
if ($listeners.Count -ne 1 -or (Get-Process -Id $listeners[0].OwningProcess).Path -ine $want) { throw 'Cannot verify current T3 listener owner' }
$p=New-Object -ComObject HNetCfg.FwPolicy2
$profiles=Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object {[pscustomobject]@{profile=$_.Name;enabled=$_.Enabled.ToString();default_inbound=$_.DefaultInboundAction.ToString()}}
$summary = foreach($r in $p.Rules){
    if(-not $r.Enabled -or $r.Direction -ne 1 -or $r.Protocol -notin 6,256) {continue}
    $program=[Environment]::ExpandEnvironmentVariables([string]$r.ApplicationName)
    $matchesPath=$program -ieq $want
    $appFree=[string]::IsNullOrEmpty($program) -or $program -eq '*'
    if(-not ($matchesPath -or $appFree)){continue}
    $portList=if($r.Protocol -eq 6){[string]$r.LocalPorts}else{'*'}
    $direct=($portList -split ',') -contains '3773'
    $anyPort=($portList -in '','*')
    if(-not ($direct -or ($matchesPath -and $anyPort))){continue}
    [pscustomobject]@{action=if($r.Action -eq 1){'allow'}else{'block'};profileMask=$r.Profiles;enabled_profile=($p.CurrentProfileTypes -band $r.Profiles) -ne 0;protocol=$r.Protocol;installed_app_path=$matchesPath;program_any=$appFree;port_3773=$direct;any_port=$anyPort;any_remote=($r.RemoteAddresses -eq '*');any_local=($r.LocalAddresses -eq '*');all_interfaces=($r.InterfaceTypes -eq 'All');service_specific=[bool]$r.ServiceName}
}
[pscustomobject]@{utc=[DateTime]::UtcNow.ToString('o');scope="Windows Firewall policy read at standard privilege. Enabled inbound TCP or Any-protocol rules for installed T3 path with any/3773 ports or explicit TCP 3773 and any program. Excludes ranges and other constraints. No remote connectivity inference.";active_profile_mask=$p.CurrentProfileTypes;wildcard_v4=($listeners[0].LocalAddress -eq '0.0.0.0');profiles=@($profiles);matching_rules=@($summary)} |ConvertTo-Json -Depth 4
