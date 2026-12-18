param([switch]$NoBrowser, [switch]$Demo)
# Process-only execution policy is set by the launcher, never changed globally.
. "$PSScriptRoot\common.ps1"
$launcher = if ($Demo) { 'START.bat' } else { 'START_PAPER.bat' }
if ($Demo) {
    Write-Host 'OKX DEMO | Initializing local data service. PAPER locked. OKX login follows setup.' -ForegroundColor Cyan
} else { Write-Host 'BTC QUANT OS | PAPER SETUP | No real orders' -ForegroundColor Cyan }
try {
    Protect-LocalFile $script:Runtime
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 is required.' }
    if (-not (Test-Path $script:Python)) {
        $basePython = $null
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) {
            $value = & $py.Source -3.12 -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0) { $basePython = [string]$value }
        }
        if (-not $basePython) {
            $candidate = Get-Command python -ErrorAction SilentlyContinue
            if ($candidate) {
                $version = & $candidate.Source -c 'import sys; print(str(sys.version_info.major)+"."+str(sys.version_info.minor))' 2>$null
                if ($version -eq '3.12') { $basePython = $candidate.Source }
            }
        }
        if (-not $basePython) {
            Write-Host 'Step 1: install Python 3.12 x64 from https://www.python.org/downloads/windows/ (include the py launcher). Then reopen the same launcher.'
            throw 'Python 3.12 not detected. No installation attempted.'
        }
        Invoke-Checked $basePython @('-m','venv','.venv')
    }
    Invoke-Checked $script:Python @('-c','import sys; assert sys.version_info[:2] == (3,12)')
    & $script:Python -I scripts\readiness.py python
    if ($LASTEXITCODE -ne 0) {
        Invoke-Checked $script:Python @('-m','pip','install','--disable-pip-version-check','-r','requirements/runtime.txt','-e','.')
    } else { Write-Host 'Python dependencies already installed.' }
    Save-Stage 'python-ready'
    $node = Get-Command node -ErrorAction SilentlyContinue
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    # Release archives contain a compiled terminal. Node is needed only for source checkouts.
    & $script:Python -I scripts\readiness.py dashboard
    if ($LASTEXITCODE -ne 0) {
        if (-not $node -or -not $npm) {
            Write-Host 'Step 2: compiled UI missing or outdated. Use the compiled release ZIP or install Node.js 22 x64 and reopen the same launcher.'
            throw 'Node/npm required to compile a source checkout.'
        }
        $major = [int]((& $node.Source --version).TrimStart('v').Split('.')[0])
        if ($major -lt 22) { throw 'Install Node.js 22 LTS or 24 LTS from https://nodejs.org/en/download, then rerun.' }
        Invoke-Checked $npm.Source @('ci','--prefix','frontend')
        Invoke-Checked $npm.Source @('run','build','--prefix','frontend')
        Invoke-Checked $script:Python @('-I','scripts\readiness.py','built')
    } else { Write-Host 'Dashboard ready.' }
    Save-Stage 'frontend-ready'
    if (-not (Test-Path '.env')) {
        $pg = Find-PgTool 'psql'
        if (-not $pg) {
            Write-Host 'Step 3: install PostgreSQL 17 x64 using https://www.postgresql.org/download/windows/ . Keep the chosen administrator password local. Do not create a second instance if one is already installed. Then rerun.'
            throw 'PostgreSQL client not detected.'
        }
        Write-Host 'Select existing local folders. Nothing will be formatted, moved or removed.'
        $dataRoot = Read-Host 'Existing data folder (example E:\BTCData)'
        $backupRoot = Read-Host 'Existing backup folder on a separate destination'
        if (-not (Test-Path $dataRoot -PathType Container) -or -not (Test-Path $backupRoot -PathType Container)) { throw 'Both folders must already exist. Create the folders in Explorer and rerun.' }
        $dataRoot = [IO.Path]::GetFullPath($dataRoot)
        $backupRoot = [IO.Path]::GetFullPath($backupRoot)
        if ([IO.Path]::GetFullPath($dataRoot) -eq [IO.Path]::GetFullPath($backupRoot)) { throw 'Data and backup folders must differ.' }
        Write-Host 'Using an existing PostgreSQL service; no new instance or service will be created.'
        $hostName = '127.0.0.1'
        $portInput = Read-Host 'PostgreSQL port [5432]'
        $port = if ($portInput) { [int]$portInput } else { 5432 }
        $adminInput = Read-Host 'PostgreSQL administrator [postgres]'
        $admin = if ($adminInput) { $adminInput } else { 'postgres' }
        $secure = Read-Host 'PostgreSQL administrator password (never saved)' -AsSecureString
        $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try {
            $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
            $mode = 'okx'
            if (-not $Demo) {
                $modeInput = Read-Host 'Feed: okx (public live, no keys) or fixture (synthetic offline) [okx]'
                $mode = if ($modeInput) { $modeInput.Trim().ToLower() } else { 'okx' }
                if ($mode -notin @('okx','fixture')) { throw 'Choose okx or fixture.' }
            }
            $payload = @{host=$hostName;port=$port;admin=$admin;database='btc_quant';password=$plain;data_root=$dataRoot;backup_root=$backupRoot;feed_mode=$mode} | ConvertTo-Json -Compress
            # Only stdin carries the password: no command line, history or transcript.
            $payload | & $script:Python -m btc_os.cli db-setup
            if ($LASTEXITCODE -ne 0) { throw 'Database setup failed. Existing databases/roles are never overwritten. Check PostgreSQL locally; see OPERATIONS.md.' }
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
            $plain = $null; $payload = $null; $secure = $null
        }
        Protect-LocalFile (Join-Path $script:RepoRoot '.env')
        if ($Demo) {
            $fred = Read-FredKey
            if ($fred) {
                try { [IO.File]::AppendAllText((Join-Path $script:RepoRoot '.env'), "`r`nBTC_INTEL_FRED_KEY=$fred`r`n") }
                finally { $fred=$null }
            }
        }
    } else {
        Write-Host 'Existing local .env preserved; resuming.'
        & $script:Python -m btc_os.cli smoke
        if ($LASTEXITCODE -ne 0) {
            Write-Host 'Check existing .env, PostgreSQL service, and backup before applying an R1-to-R2 migration.'
            throw 'Database check failed. For an existing R1 database, run scripts\migrate_intelligence.ps1 explicitly.'
        }
    }
    Protect-LocalFile (Join-Path $script:RepoRoot '.env')
    Save-Stage 'database-ready'
    Invoke-Checked $script:Python @('-m','btc_os.cli','smoke')
    # No migrations run under the runtime role. Administrative migrations are isolated.
    Save-Stage 'smoke-passed'
    & "$PSScriptRoot\start.ps1"
    if (-not $?) { throw 'Application startup failed.' }
    & "$PSScriptRoot\verify_release.ps1"
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:8765' }
    Save-Stage 'complete'
    if ($Demo) { Write-Host 'Local service ready. Keep PAPER locked.' -ForegroundColor Green; return }
    Write-Host 'PAPER ready. Kill switch ON; strategy OFF. Read the feed label before unlocking PAPER.' -ForegroundColor Green
    if (Get-Command ollama -ErrorAction SilentlyContinue) {
        Write-Host 'Ollama detected. Use scripts\setup_ollama.ps1 -Pull -Benchmark to opt in to R2 model setup.'
    } else {
        Write-Host 'Optional R2 model setup: install Ollama from https://ollama.com/download/windows, then run scripts\setup_ollama.ps1.'
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "Resume with $launcher. Diagnostics: scripts\doctor.ps1. Keep passwords local."
    exit 1
}
