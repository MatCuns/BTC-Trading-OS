param([string]$ModelsPath, [switch]$Pull, [switch]$Benchmark, [switch]$CpuOnly)
. "$PSScriptRoot\common.ps1"
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) {
    Write-Host 'Install Ollama from https://ollama.com/download/windows, then rerun this script.'
    throw 'Ollama executable not found. PAPER does not require it.'
}
if ($ModelsPath) {
    if (-not (Test-Path $ModelsPath -PathType Container)) { throw 'Create the models directory first.' }
    $resolvedModels = (Resolve-Path $ModelsPath).Path
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $resolvedModels, 'User')
    $env:OLLAMA_MODELS = $resolvedModels
    Write-Host "Model storage set to $resolvedModels for the Windows user. Restart the Ollama tray app to apply."
    return
}
try {
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/version' -TimeoutSec 5
    Write-Host "Local Ollama $($health.version)"
} catch {
    throw 'Start the Ollama app on Windows and check the loopback endpoint 127.0.0.1:11434.'
}
if ($Pull) { Invoke-Checked $ollama.Source @('pull', 'qwen3:1.7b') }
if ($Benchmark) {
    $arguments = @('.\scripts\benchmark_ollama.py')
    if ($CpuOnly) { $arguments += '--cpu-only' }
    $processes = @(Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue)
    foreach ($process in $processes) {
        try { $process.PriorityClass = 'BelowNormal' } catch { Write-Host 'Could not lower an Ollama process priority.' }
    }
    Invoke-Checked $script:Python $arguments
    $workingSet = (@(Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue) | Measure-Object -Property WorkingSet64 -Sum).Sum
    Write-Host "Ollama working set after benchmark (bytes; not peak): $workingSet"
}
