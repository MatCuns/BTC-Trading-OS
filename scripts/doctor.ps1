param([ValidateRange(0, 168)][int]$ObserveHours = 0)
. "$PSScriptRoot\common.ps1"
function Read-PaperObservation {
    $report = @{utc=[DateTime]::UtcNow.ToString('o');python=(Test-Path $script:Python);config_present=(Test-Path '.env');frontend=(Test-Path 'frontend\dist\index.html');windows=[Environment]::OSVersion.VersionString;live_enabled=$false}
    if (Test-Path 'release-manifest.json') {
        $report.release = Get-Content 'release-manifest.json' -Raw | ConvertFrom-Json |
            Select-Object version, sha, schema, environment
    }
    try { $report.health = Invoke-RestMethod 'http://127.0.0.1:8765/api/health' -TimeoutSec 3 } catch { $report.health = 'unreachable' }
    try {
        $intel = Invoke-RestMethod 'http://127.0.0.1:8765/api/intelligence' -TimeoutSec 3
        $report.intelligence = $intel | Select-Object status, mode, asof_utc, coverage, inputs, runtime_metrics, calibration, extractions, news_validation
        $report.sources = @($intel | ForEach-Object { $_.PSObject.Properties['sources'] } |
            ForEach-Object { $_.Value } | Select-Object source, state, detail, errors, successes)
    } catch { $report.intelligence = 'unreachable' }
    if ($ObserveHours -gt 0) {
        try {
            $os = Get-CimInstance Win32_OperatingSystem
            $report.free_memory_kib = [long]$os.FreePhysicalMemory
            $report.total_memory_kib = [long]$os.TotalVisibleMemorySize
            $report.cpu_load_percent = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
            $report.disks = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID, FreeSpace, Size)
        } catch { $report.hardware = 'unavailable' }
        $nvidia = Get-Command nvidia-smi -ErrorAction SilentlyContinue
        if ($nvidia) {
            $gpu = & $nvidia.Source --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader,nounits 2>$null
            if ($LASTEXITCODE -eq 0) { $report.gpu_used_mib_total_mib_utilization_percent = @($gpu) }
        }
    }
    $report
}
# Whitelist only: no environment variables, credentials, raw logs or process command lines.
$deadline = [DateTime]::UtcNow.AddHours($ObserveHours)
do {
    $report = Read-PaperObservation
    $report | ConvertTo-Json -Depth 9 | Tee-Object -FilePath (Join-Path $script:Runtime 'doctor-redacted.json')
    if ($ObserveHours -gt 0) {
        $report | ConvertTo-Json -Depth 9 -Compress | Add-Content -Encoding UTF8 (Join-Path $script:Runtime 'r2-observations-redacted.jsonl')
        $remaining = ($deadline - [DateTime]::UtcNow).TotalSeconds
        if ($remaining -le 0) { break }
        Start-Sleep -Seconds ([math]::Min(300, [math]::Ceiling($remaining)))
    }
} while ($ObserveHours -gt 0)
