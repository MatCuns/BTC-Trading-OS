# Isolated Windows fixture for the same first_run wizard used by the compiled ZIP.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:BTC_DATABASE_URL -notmatch '/btc_test$' -or (Test-Path '.env')) {
    throw 'Only run in a clean CI test checkout.'
}
$old = New-Item -ItemType Directory -Path (Join-Path $env:RUNNER_TEMP ([guid]::NewGuid().ToString('N')))
$original = @("BTC_DATABASE_URL=$env:BTC_DATABASE_URL", 'BTC_FEED_MODE=fixture','BTC_INTEL_FRED_KEY=old')
$previousFile = Join-Path $old.FullName '.env'
$original | Set-Content $previousFile -Encoding ascii
$env:BTC_INTEL_ENABLED = 'false'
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
