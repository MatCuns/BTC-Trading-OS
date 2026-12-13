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
        if ($worker.CreationDate -lt $proc.CreationDate -or -not $worker.ExecutablePath -or $worker.CommandLine -notmatch '\s-m\s+btc_os\s*$' -or $worker.CommandLine.IndexOf($script:Python,[StringComparison]::OrdinalIgnoreCase) -lt 0) {
            throw 'Cannot verify the Python worker for this installation. No process was stopped.'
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
