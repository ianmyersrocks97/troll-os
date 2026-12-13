# Owner-started foreground loop. Create ledger\overseer\STOP to stop.
param(
    [string]$Root = 'D:\hive-work\hx-resume-20261213\integration',
    [ValidateRange(1,2147483647)][int]$MaxSessions = 40
)
$Expected = 'D:\hive-work\hx-resume-20261213\integration'
if ([IO.Path]::GetFullPath($Root) -ne $Expected -or !(Test-Path -LiteralPath (Join-Path $Expected '.git') -PathType Leaf)) {
    throw 'Wrong worktree'
}
$Led = Join-Path $Expected 'ledger\overseer'
$Tasks = 'D:\hive-work\hexgenie-tasks'
$Cli = 'C:\Users\ianmy\AppData\Roaming\npm\node_modules\@openai\codex\node_modules\@openai\codex-win32-x64\vendor\x86_64-pc-windows-msvc\bin\codex.exe'
$Resume = (Get-Content -LiteralPath (Join-Path $Led 'RESUME_PROMPT.md') -Raw -Encoding UTF8).Trim() -replace 'Run mode: interactive\.', 'Run mode: runner.'
if ($Resume -notmatch 'Run mode: runner\.' -or $Resume.Contains('"')) { throw 'Check the resume prompt' }
function Invoke-Overseer([string]$Prompt, [string]$LastMessage) {
    $extra = @()
    if (Test-Path -LiteralPath $Tasks -PathType Container) { $extra += @('--add-dir', $Tasks) }
    & $Cli --no-daemon exec --sandbox workspace-write --ephemeral --cd $Expected @extra --output-last-message $LastMessage $Prompt
}
$noExit = 0
$run = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')
$pattern = '^OVERSEER_EXIT status=(ROTATE|COOLDOWN|STOP|HALT|BLOCKED|COMPLETE) resume_after=(\S+) done=\d+ ready=\d+ waiting=\d+ blocked=\d+$'
Push-Location -LiteralPath $Expected
try {
    $lease = [IO.File]::Open((Join-Path $Led 'owner-runner.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    :outer for ($i=1; $i -le $MaxSessions; $i++) {
        if (Test-Path -LiteralPath (Join-Path $Led 'STOP')) { Write-Host 'STOP file found.'; break outer }
        if ((git --no-optional-locks rev-parse --show-toplevel) -ne $Expected.Replace('\','/') -or
            (git --no-optional-locks branch --show-current) -ne 'hx/next03-20261213') { throw 'Unexpected checkout' }
        $prefix = Join-Path $Led ('session_{0}_{1:D3}' -f $run,$i)
        $final = "$prefix.final.log"
        Invoke-Overseer $Resume $final 2>&1 | Tee-Object -FilePath "$prefix.log"
        $line = ''
        if (Test-Path -LiteralPath $final -PathType Leaf) {
            $line = ([string](Get-Content -LiteralPath $final -Tail 1 -Encoding UTF8)).Trim()
        }
        if ($line -notmatch $pattern) {
            if (++$noExit -ge 3) { Write-Host 'Three sessions ended without a valid exit.'; break outer }
            Start-Sleep -Seconds 120
            continue
        }
        $noExit = 0
        $status = $Matches[1]
        $after = $Matches[2]
        if ($status -eq 'ROTATE') { Start-Sleep -Seconds 15; continue }
        if ($status -ne 'COOLDOWN') { Write-Host $line; break outer }
        $until = [DateTimeOffset]::MinValue
        if (-not [DateTimeOffset]::TryParse($after, [ref]$until)) { Write-Host 'Missing cooldown time. Check HANDOFF.md.'; break outer }
        while ([DateTimeOffset]::UtcNow -lt $until) {
            if (Test-Path -LiteralPath (Join-Path $Led 'STOP')) { break outer }
            Start-Sleep -Seconds ([math]::Min(60,[math]::Max(1,($until-[DateTimeOffset]::UtcNow).TotalSeconds)))
        }
    }
} finally { if ($null -ne $lease) { $lease.Dispose() }; Pop-Location }
Write-Host 'Runner stopped. See ledger\overseer\HANDOFF.md.'
