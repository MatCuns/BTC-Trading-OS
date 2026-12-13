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
    if ($LASTEXITCODE -ne 0) { throw "Step failed (exit $LASTEXITCODE). Rerun START_PAPER.bat to resume." }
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
