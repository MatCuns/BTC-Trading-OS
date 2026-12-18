Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$env:PYTHONIOENCODING = 'utf-8'
$script:RepoRoot = Split-Path $PSScriptRoot -Parent
Set-Location $script:RepoRoot
$script:Runtime = Join-Path $script:RepoRoot '.runtime'
New-Item -ItemType Directory -Force $script:Runtime | Out-Null
$script:Python = Join-Path $script:RepoRoot '.venv\Scripts\python.exe'
function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Step failed (exit $LASTEXITCODE). Reopen the same launcher to resume." }
}
function Find-PgTool {
    param([string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $roots = @(Get-ChildItem "$env:ProgramFiles\PostgreSQL" -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending)
    foreach ($root in $roots) {
        $candidate = Join-Path $root.FullName "bin\$Name.exe"
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}
function Save-Stage {
    param([string]$Stage)
    @{stage=$Stage;utc=[DateTime]::UtcNow.ToString('o');environment='INTERNAL_PAPER'} | ConvertTo-Json | Set-Content (Join-Path $script:Runtime 'setup-state.json') -Encoding UTF8
}
function Protect-LocalFile {
    param([string]$Path)
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $grant = if (Test-Path $Path -PathType Container) { '(OI)(CI)F' } else { '(F)' }
    & icacls.exe $Path '/inheritance:r' '/grant:r' "${identity}:$grant" "SYSTEM:$grant" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Unable to restrict local configuration permissions.' }
}

function Assert-PaperOwner {
    param($Process)
    # A missing CIM path is common across different Windows elevation levels.
    if (-not $Process.ExecutablePath -or -not $Process.CommandLine) {
        throw 'Cannot verify process identity. Use the same Windows account and elevation as START. No process was stopped.'
    }
    if ($Process.ExecutablePath -ne $script:Python -or $Process.CommandLine -notmatch '\s-m\s+btc_os\s*$') {
        throw 'PID ownership mismatch. Refusing to manage another process.'
    }
    $stampFile = Join-Path $script:Runtime 'app.birth'
    if (Test-Path $stampFile) {
        $birth = [string]$Process.CreationDate.ToUniversalTime().Ticks
        if ($birth -ne (Get-Content $stampFile -Raw).Trim()) { throw 'PID reused. Check local process identity.' }
    }
}

function Find-PreviousInstall {
    param([string[]]$Candidates=@('C:\BTC-Quant-OS-R33','C:\BTC-Quant-OS-R32','C:\BTC-Quant-OS-R31','C:\BTC-Quant-OS-R3'))
    foreach ($candidate in $Candidates) {
        if ($candidate -ne $script:RepoRoot -and (Test-Path -LiteralPath (Join-Path $candidate '.env') -PathType Leaf)) {
            return $candidate
        }
    }
}

function Read-FredKey {
    while ($true) {
        $key = Read-Host 'FRED key (hidden, Enter keeps existing configuration)' -AsSecureString
        try {
            if (-not $key.Length) { return }
            $value = [Net.NetworkCredential]::new('', $key).Password.Trim()
            if ($value -cmatch '^[a-z0-9]{32}$') { return $value }
            Write-Host 'Expected 32 lowercase letters or digits. Try again or press Enter.'
        } finally {
            $key.Dispose()
            $value=$null
        }
    }
}

function Assert-PreviousStopped {
    param([string]$Previous)
    foreach ($flag in @('app.pid','demo.lock','demo.stop')) {
        if (Test-Path -LiteralPath (Join-Path $Previous ".runtime\$flag")) {
            throw 'Previous session needs attention. Complete STOP_DEMO and STOP_PAPER in its folder before upgrading.'
        }
    }
    $previousLock = Join-Path $Previous '.runtime\demo-launcher.lock'
    if (Test-Path -LiteralPath $previousLock) {
        $handle = [IO.File]::Open($previousLock, 'Open', 'Read', 'None')
        $handle.Dispose()
    }
}

function Copy-DemoDatabaseKey {
    param([string]$Previous)
    $from = Join-Path $Previous '.runtime\demo-db.key'
    $to = Join-Path $script:Runtime 'demo-db.key'
    if (-not (Test-Path -LiteralPath $from -PathType Leaf)) {
        if (Test-Path -LiteralPath $to) { throw 'Cannot verify existing DEMO database key.' }
        return
    }
    if (Test-Path -LiteralPath $to) {
        if ((Get-FileHash -LiteralPath $from).Hash -ne (Get-FileHash -LiteralPath $to).Hash) {
            throw 'Conflicting DEMO database keys. Both preserved.'
        }
        return
    }
    $staged = Join-Path $script:Runtime ([guid]::NewGuid().ToString('N') + '.tmp')
    try {
        [IO.File]::WriteAllBytes($staged, [IO.File]::ReadAllBytes($from))
        Protect-LocalFile $staged
        [IO.File]::Move($staged, $to)
    } finally {
        if (Test-Path -LiteralPath $staged) { Remove-Item -LiteralPath $staged }
    }
}

function Get-DemoSetup {
    param([string]$Previous, [string]$Root=$script:RepoRoot)
    if (-not (Test-Path -LiteralPath (Join-Path $Root '.env') -PathType Leaf)) {
        if ($Previous) { return 'upgrade' }
        return 'first'
    }
    $pythonPath = Join-Path $Root '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $pythonPath) {
        # Never change packages under a running service. start.ps1 validates PID ownership.
        if (Test-Path -LiteralPath (Join-Path $Root '.runtime\app.pid')) { return 'resume' }
        if (Test-Path -LiteralPath (Join-Path $Root '.runtime\setup-state.json')) {
            & $pythonPath -I (Join-Path $Root 'scripts\readiness.py') python
            if ($LASTEXITCODE -eq 0) {
                & $pythonPath -I (Join-Path $Root 'scripts\readiness.py') dashboard
                if ($LASTEXITCODE -eq 0) { return 'resume' }
            }
        }
    }
    return 'repair'
}
