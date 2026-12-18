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

# Check the installed fast path without any OKX credentials or account traffic.
. "$PSScriptRoot\common.ps1"
if ((Get-DemoSetup -Root $old.FullName) -ne 'repair') { throw 'Partial config not detected' }
if ((Get-DemoSetup -Previous $old.FullName) -ne 'resume') { throw 'Ready installation not detected' }
$prior = Join-Path $old.FullName '.runtime'
New-Item -ItemType Directory -Path $prior | Out-Null
if ((Get-DemoSetup -Root $prior) -ne 'first') { throw 'First run missed' }
if ((Get-DemoSetup -Root $prior -Previous $old.FullName) -ne 'upgrade') { throw 'Upgrade missed' }
if (Find-PreviousInstall -Candidates @($script:RepoRoot)) { throw 'Self import' }
if (Find-PreviousInstall -Candidates @((Join-Path $prior 'empty'))) { throw 'False upgrade' }
if ((Find-PreviousInstall -Candidates @($old.FullName)) -ne $old.FullName) { throw 'Upgrade missed' }
foreach ($flag in @('app.pid','demo.lock','demo.stop')) {
    $file = Join-Path $prior $flag
    'test' | Set-Content $file
    $blocked = $false
    try { Assert-PreviousStopped $old.FullName } catch { $blocked=$true }
    if (-not $blocked) { throw "Did not reject $flag" }
    Remove-Item $file
}
$script:Runtime = (New-Item -ItemType Directory -Path (Join-Path $old.FullName 'destination')).FullName
$keyPath = Join-Path $prior 'demo-db.key'
'fixture' | Set-Content $keyPath
Copy-DemoDatabaseKey $old.FullName
Copy-DemoDatabaseKey $old.FullName
'different' | Set-Content $keyPath
$blocked = $false
try { Copy-DemoDatabaseKey $old.FullName } catch { $blocked=$true }
if (-not $blocked -or (Get-Content (Join-Path $script:Runtime 'demo-db.key')) -ne 'fixture') { throw 'DEMO key conflict not preserved' }
Invoke-Checked $script:Python @('-I','scripts\readiness.py','python')
Invoke-Checked $script:Python @('-I','scripts\readiness.py','dashboard')
