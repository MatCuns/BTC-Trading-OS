. "$PSScriptRoot\common.ps1"
Write-Host 'BTC QUANT OS | OKX DEMO | LIVE disabled' -ForegroundColor Cyan
Write-Host 'Keep PAPER locked. Only Avvia DEMO authorizes simulated orders. Stop via STOP_DEMO.bat and wait for STOPPED_FLAT.'
try {
    $lease = [IO.File]::Open((Join-Path $script:Runtime 'demo-launcher.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
} catch {
    throw 'START already open or runtime inaccessible. Check the existing DEMO window.'
}
try {
    # Apply the DEMO service profile only in this process tree. Keep the local .env intact.
    $env:BTC_PAPER_STRATEGY='multifactor'
    $env:BTC_STRATEGY_ENABLED='false'
    $env:BTC_INTEL_ENABLED='true'
    $env:BTC_INTEL_OLLAMA_ENABLED='true'
    $env:BTC_INTEL_PAPER_FILTER_ENABLED='false'
    $env:BTC_INTEL_X_BUDGET_ACCEPTED='false'
    $previous = if (-not (Test-Path '.env')) { Find-PreviousInstall } else { '' }
    $mode = Get-DemoSetup -Previous $previous
    Write-Host "Local setup: $mode"
    if ($mode -eq 'upgrade') {
        & "$PSScriptRoot\upgrade_r3.ps1" -Previous $previous -Demo -NoBrowser
    } elseif ($mode -eq 'resume') {
        & "$PSScriptRoot\start.ps1"
    } else {
        if ($mode -eq 'first' -and (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)) {
            throw 'Port 8765 occupied. Stop the old service before first setup.'
        }
        & "$PSScriptRoot\first_run.ps1" -NoBrowser -Demo
    }
    if (-not $?) { throw 'DEMO data service failed.' }
    $health = Invoke-RestMethod 'http://127.0.0.1:8765/api/health' -TimeoutSec 5
    if ($health.version -ne '0.3.4' -or $health.environment_id -ne 'INTERNAL_PAPER' -or $health.live_enabled -or -not $health.database -or -not $health.reconciled -or 'KILL_SWITCH' -notin $health.risk_flags) {
        throw 'Check the local service version, PAPER lock and database reconciliation.'
    }
    Protect-LocalFile $script:Runtime
    & $script:Python -I -c 'import tkinter'
    if ($LASTEXITCODE -ne 0) { throw 'Enable Tcl/Tk in Python 3.12 and reopen START.bat.' }
    Write-Host 'Enter OKX DEMO credentials in the window. A pending stop only reconciles and closes owned DEMO exposure.'
    & $script:Python -I -m btc_os.demo_runner --okx-demo --gui
    $code = $LASTEXITCODE
} finally {
    $lease.Dispose()
}
exit $code
