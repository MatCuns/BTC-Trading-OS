param([string]$Previous,[switch]$NoBrowser,[switch]$Demo)
. "$PSScriptRoot\common.ps1"
if (-not $Previous) { $Previous = Find-PreviousInstall }
if (-not $Previous) { throw 'No previous configuration. Use START.bat for a fresh DEMO setup.' }
Write-Host "Previous PAPER folder: $Previous"
$source = Join-Path $Previous '.env'
$dest = Join-Path $script:RepoRoot '.env'
if (-not (Test-Path $source -PathType Leaf) -or $source -eq $dest) {
    throw 'Extract into a NEW folder. Previous R3 configuration not found or same folder.'
}
if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Stop previous PAPER first. No process or position will be changed by this installer.'
}
if (Test-Path (Join-Path $Previous '.runtime\app.pid')) {
    throw 'Previous installation has a recorded process. Use its STOP_PAPER.bat first.'
}
Assert-PreviousStopped $Previous
if (-not (Test-Path $dest)) {
    $text = [IO.File]::ReadAllText($source)
    if ($text -notmatch '(?im)^\s*BTC_DATABASE_URL\s*=') { throw 'Expected existing PAPER database configuration.' }
    # Set only the combined trial profile. Preserve connection, risk and data settings.
    $profileValues = [ordered]@{
        BTC_PAPER_STRATEGY='multifactor'
        BTC_STRATEGY_ENABLED='false'
        BTC_INTEL_ENABLED='true'
        BTC_INTEL_OLLAMA_ENABLED='true'
        BTC_INTEL_OLLAMA_CPU_ONLY='false'
        BTC_INTEL_PAPER_FILTER_ENABLED='false'
        BTC_INTEL_X_BUDGET_ACCEPTED='false'
    }
    foreach ($setting in $profileValues.Keys) {
        $text = $text -replace ("(?im)^[ \t]*(?:export[ \t]+)?"+$setting+"[ \t]*=.*$"), ''
        $text += "`r`n$setting=$($profileValues[$setting])"
    }
    $text += "`r`n"
    Write-Host 'Importing local data configuration. Keep PAPER locked.'
    $value = $null
    try {
        if (-not $Demo -or $text -notmatch '(?im)^\s*(?:export[ \t]+)?BTC_INTEL_FRED_KEY[ \t]*=[ \t]*[^\s#]') {
            $value = Read-FredKey
        }
        if ($value) {
            $text = $text -replace '(?im)^[ \t]*(?:export[ \t]+)?BTC_INTEL_FRED_KEY[ \t]*=.*$', ''
            $text += "`r`nBTC_INTEL_FRED_KEY=$value`r`n"
        }
        Protect-LocalFile $script:Runtime
        $temp = Join-Path $script:Runtime ('config-' + [guid]::NewGuid().ToString('N') + '.tmp')
        [IO.File]::WriteAllText($temp,$text,[Text.UTF8Encoding]::new($false))
        Protect-LocalFile $temp
        Copy-DemoDatabaseKey $Previous
        [IO.File]::Move($temp,$dest)
    } finally {
        $value=$null
        $text=$null
        if ((Test-Path variable:temp) -and (Test-Path $temp)) { Remove-Item -LiteralPath $temp }
    }
} else { Write-Host 'Resuming with existing local configuration.' }
& "$PSScriptRoot\first_run.ps1" -NoBrowser:$NoBrowser -Demo:$Demo
if (-not $?) { throw 'Setup failed.' }
