. "$PSScriptRoot\common.ps1"
Write-Host 'BTC QUANT OS | OKX DEMO | Automatic simulated orders | LIVE disabled' -ForegroundColor Cyan
Write-Host 'Dedicated DEMO account only. Stop with STOP_DEMO.bat and wait for STOPPED_FLAT.'
if (-not (Test-Path '.env')) {
    & "$PSScriptRoot\upgrade_r3.ps1" -NoBrowser
} elseif (-not (Test-Path $script:Python) -or -not (Test-Path (Join-Path $script:Runtime 'app.pid'))) {
    & "$PSScriptRoot\first_run.ps1" -NoBrowser
} else {
    & "$PSScriptRoot\start.ps1"
}
if (-not $?) { throw 'DEMO data service failed.' }
Protect-LocalFile $script:Runtime
Write-Host 'Keep PAPER locked. A pending stop will only reconcile and close owned DEMO exposure.'
& $script:Python -m btc_os.demo_runner --okx-demo
exit $LASTEXITCODE
