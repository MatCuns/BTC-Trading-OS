param([switch]$Once)
. "$PSScriptRoot\common.ps1"
$pause = Join-Path $script:Runtime 'paper-watchdog.paused'
$journal = Join-Path $script:Runtime 'watchdog-redacted.json'
$failed = 0
do {
    $action = 'none'
    if (Test-Path $pause) {
        $status = 'paused'
        $failed = 0
    } else {
        $health = $null
        try { $health = Invoke-RestMethod 'http://127.0.0.1:8765/api/health' -TimeoutSec 3 } catch { }
        if ($health -and ($health.environment_id -ne 'INTERNAL_PAPER' -or $health.live_enabled -ne $false)) {
            $status = 'unexpected_environment'
            $failed = 0
        } elseif ($health -and $health.reconciled -and $health.database) {
            $status = 'healthy'
            $failed = 0
        } else {
            $failed++
            $status = if ($health) { 'reconciliation_needed' } else { 'unreachable' }
            if ($failed -ge 3 -and -not $Once -and -not (Test-Path $pause)) {
                & $script:Python -m btc_os.cli smoke | Out-Null
                if ($LASTEXITCODE -eq 0 -and -not (Test-Path $pause)) {
                    try {
                        & "$PSScriptRoot\stop.ps1" -FromWatchdog
                        if (-not (Test-Path $pause)) {
                            & "$PSScriptRoot\start.ps1" -FromWatchdog
                            $action = 'managed_restart_attempted'
                        }
                    } catch { $action = 'restart_failed_check_local_diagnostics' }
                } else { $action = 'waiting_for_database_and_schema' }
                $failed = 0
            }
        }
    }
    if ($action -ne 'none') {
        @{utc=[DateTime]::UtcNow.ToString('o');status=$status;action=$action} | ConvertTo-Json -Compress |
            Set-Content (Join-Path $script:Runtime 'last-recovery.json') -Encoding UTF8
    }
    $report = @{utc=[DateTime]::UtcNow.ToString('o');status=$status;action=$action;environment='INTERNAL_PAPER'} | ConvertTo-Json -Compress
    $report | Set-Content $journal -Encoding UTF8
    if ($Once) { $report } else { Start-Sleep -Seconds 30 }
} while (-not $Once)
