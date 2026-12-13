# Isolated Windows fixture for the same first_run wizard used by the compiled ZIP.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:BTC_DATABASE_URL -notmatch '/btc_test$' -or (Test-Path '.env')) {
    throw 'Only run in a clean CI test checkout.'
}
$old = New-Item -ItemType Directory -Path (Join-Path $env:RUNNER_TEMP ([guid]::NewGuid().ToString('N')))
$original = @("BTC_DATABASE_URL=$env:BTC_DATABASE_URL", 'BTC_FEED_MODE=fixture','BTC_INTEL_FRED_KEY=old','BTC_INTEL_ENABLED=false','export BTC_INTEL_OLLAMA_ENABLED=no','BTC_INTEL_PAPER_FILTER_ENABLED=true','BTC_PAPER_STRATEGY=reference','BTC_TRADE_LOSS_BUDGET=0.004')
$previousFile = Join-Path $old.FullName '.env'
$original | Set-Content $previousFile -Encoding ascii
Remove-Item Env:BTC_INTEL_ENABLED -ErrorAction SilentlyContinue
function Read-Host {
    param([string]$Prompt,[switch]$AsSecureString)
    if (-not $AsSecureString -or $Prompt -notlike 'FRED key*') { throw 'Unexpected request for input' }
    ConvertTo-SecureString ('0' * 32) -AsPlainText -Force
}
& "$PSScriptRoot\upgrade_r3.ps1" -Previous $old.FullName -NoBrowser
if (-not $?) { throw 'Upgrade fixture failed.' }
$imported = @(Get-Content '.env' | Where-Object { $_ -like 'BTC_INTEL_FRED_KEY=*' })
if ($imported.Count -ne 1 -or $imported[0] -ne ('BTC_INTEL_FRED_KEY=' + ('0' * 32))) { throw 'Unexpected key import' }
if (Compare-Object $original (Get-Content $previousFile)) { throw 'Previous configuration changed' }

foreach ($line in @('BTC_PAPER_STRATEGY=multifactor','BTC_STRATEGY_ENABLED=false','BTC_INTEL_OLLAMA_ENABLED=true','BTC_INTEL_ENABLED=true','BTC_INTEL_OLLAMA_CPU_ONLY=false','BTC_INTEL_PAPER_FILTER_ENABLED=false','BTC_TRADE_LOSS_BUDGET=0.004')) {
    $name = $line.Split('=')[0]
    $rows = @(Get-Content '.env' | Where-Object { $_ -match ("^(?:export )?"+$name+"=") })
    if ($rows.Count -ne 1 -or $rows[0] -ne $line) { throw "Incorrect trial setting: $name" }
}
$state = Invoke-RestMethod 'http://127.0.0.1:8765/api/state' -TimeoutSec 5
if ($state.reference.strategy -ne 'multifactor' -or $state.account.strategy_enabled -or -not $state.account.kill_switch -or $state.live_enabled) { throw 'Unexpected trial startup state' }
& '.\.venv\Scripts\python.exe' 'scripts\paper_trial.py' --once
if ($LASTEXITCODE -ne 0 -or -not (Get-ChildItem 'PAPER_trial_*.zip')) { throw 'Trial report missing' }
