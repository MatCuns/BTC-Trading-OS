param([switch]$FromWatchdog)
. "$PSScriptRoot\common.ps1"
$pause = Join-Path $script:Runtime 'paper-watchdog.paused'
if ($FromWatchdog -and (Test-Path $pause)) { return }
$pidFile = Join-Path $script:Runtime 'app.pid'
if (Test-Path $pidFile) {
    $oldId = [int](Get-Content $pidFile)
    $existing = Get-CimInstance Win32_Process -Filter "ProcessId=$oldId" -ErrorAction SilentlyContinue
    if ($existing) {
        Assert-PaperOwner $existing
        if (-not $FromWatchdog -and (Test-Path $pause)) { Remove-Item -LiteralPath $pause }
        Write-Host 'PAPER process already running.'
        return
    }
    Remove-Item $pidFile
}
if (-not (Test-Path '.env')) { throw 'Run START_PAPER.bat first.' }
$other = $null
try { $other = Invoke-RestMethod 'http://127.0.0.1:8765/api/health' -TimeoutSec 2 } catch { }
if ($other) { throw 'The local PAPER endpoint is already occupied by an unmanaged process.' }
$proc = Start-Process -FilePath $script:Python -ArgumentList @('-m','btc_os') -WorkingDirectory $script:RepoRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $script:Runtime 'stdout.log') -RedirectStandardError (Join-Path $script:Runtime 'stderr.log')
$proc.Id | Set-Content $pidFile
$birthFile = Join-Path $script:Runtime 'app.birth'
Remove-Item $birthFile -ErrorAction SilentlyContinue
$identity = Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.Id)"
if (-not $identity) { throw 'Launcher exited before identity verification.' }
Assert-PaperOwner $identity
$identity.CreationDate.ToUniversalTime().Ticks | Set-Content $birthFile -Encoding ascii
for ($attempt=0; $attempt -lt 30; $attempt++) {
    Start-Sleep -Milliseconds 500
    try {
        $health = Invoke-RestMethod 'http://127.0.0.1:8765/api/health' -TimeoutSec 2
        if ($health.environment_id -eq 'INTERNAL_PAPER' -and $health.database -and $health.reconciled -and -not $health.live_enabled) {
            if (-not $FromWatchdog -and (Test-Path $pause)) { Remove-Item -LiteralPath $pause }
            Write-Host 'PAPER listening on http://127.0.0.1:8765'; return
        }
    } catch { }
    if ($proc.HasExited) { throw 'PAPER exited. Run doctor.ps1; local stderr.log may help.' }
}
throw 'PAPER readiness timed out. No new orders allowed; run doctor.ps1.'
