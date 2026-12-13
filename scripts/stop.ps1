param([switch]$FromWatchdog)
. "$PSScriptRoot\common.ps1"
if (-not $FromWatchdog) {
    [DateTime]::UtcNow.ToString('o') | Set-Content (Join-Path $script:Runtime 'paper-watchdog.paused') -Encoding ascii
}
$pidFile = Join-Path $script:Runtime 'app.pid'
if (-not (Test-Path $pidFile)) { Write-Host 'No managed process recorded.'; return }
$appId = [int](Get-Content $pidFile)
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$appId"
if ($proc) {
    Assert-PaperOwner $proc
    $children = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$appId" | Where-Object { $_.Name -eq 'python.exe' })
    if ($children.Count -gt 1) { throw 'Ambiguous Python children. Check local process tree.' }
    if ($children.Count -eq 1) {
        $worker = $children[0]
        # CPython's Windows venv launcher can replace argv[0] with the base
        # interpreter. Validate that path against this exact venv instead.
        $cfg = Get-Content -LiteralPath (Join-Path $script:RepoRoot '.venv\pyvenv.cfg') -Encoding UTF8
        $allowed = @($script:Python)
        foreach ($line in $cfg) {
            if ($line -match '^home\s*=\s*(.+)$') { $allowed += Join-Path $Matches[1].Trim() 'python.exe' }
            if ($line -match '^executable\s*=\s*(.+)$') { $allowed += $Matches[1].Trim() }
        }
        if ($worker.CreationDate -lt $proc.CreationDate -or -not $worker.ExecutablePath -or $worker.ExecutablePath -notin $allowed) {
            throw 'Cannot verify Python worker executable against the selected venv. No process was stopped.'
        }
        if (-not $worker.CommandLine -or $worker.CommandLine -notmatch '\s-m\s+btc_os\s*$') {
            throw 'Cannot verify worker module. Use the same Windows account and elevation as START.'
        }
        $workerNow = Get-CimInstance Win32_Process -Filter "ProcessId=$($worker.ProcessId)"
        if (-not $workerNow -or $workerNow.ParentProcessId -ne $appId -or $workerNow.CreationDate -ne $worker.CreationDate) {
            throw 'Worker changed during verification. Retry STOP.'
        }
        # The Windows venv launcher waits for its child and then exits.
        Stop-Process -Id $worker.ProcessId -ErrorAction Stop
        Wait-Process -Id $appId -Timeout 5 -ErrorAction SilentlyContinue
    }
    $remaining = Get-CimInstance Win32_Process -Filter "ProcessId=$appId"
    if ($remaining) {
        Assert-PaperOwner $remaining
        Stop-Process -Id $appId -ErrorAction Stop
        Wait-Process -Id $appId -Timeout 5 -ErrorAction SilentlyContinue
    }
    if (Get-Process -Id $appId -ErrorAction SilentlyContinue) { throw 'Managed process still active.' }
}
Remove-Item $pidFile
Remove-Item (Join-Path $script:Runtime 'app.birth') -ErrorAction SilentlyContinue
Write-Host 'PAPER stopped. Pending paper remainder will be cancelled and reconciled on next startup.'
