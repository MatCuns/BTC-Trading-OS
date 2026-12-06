param([switch]$Full, [string]$Archive, [switch]$PrepareR2)
. "$PSScriptRoot\common.ps1"
$pg = Find-PgTool 'pg_restore'
if (-not $pg) { throw 'pg_restore not found.' }
if ($PrepareR2 -and (-not $Full -or -not $Archive)) { throw 'Use -Full -PrepareR2 with the explicit pre-upgrade -Archive.' }
$archiveArguments = @()
if ($Archive) { $archiveArguments = @('--archive',(Resolve-Path -LiteralPath $Archive).Path) }
Invoke-Checked $script:Python (@('-m','btc_os.cli','restore-check','--executable',$pg) + $archiveArguments)
if (-not $Full) { Write-Host 'Archive readable. Use restore_check.ps1 -Full for a real restore to a NEW isolated database.'; return }
$adminInput = Read-Host 'PostgreSQL administrator [postgres]'
$admin = if ($adminInput) { $adminInput } else { 'postgres' }
$secure = Read-Host 'Administrator password (never saved)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    $payload = @{admin=$admin;password=$plain} | ConvertTo-Json -Compress
    $runtimeArguments = @('-m','btc_os.cli','restore-drill','--executable',$pg) + $archiveArguments
    if ($PrepareR2) { $runtimeArguments += '--prepare-r2' }
    $payload | & $script:Python @runtimeArguments
    if ($LASTEXITCODE -ne 0) { throw 'Isolated restore failed. Operational database unchanged.' }
} finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr); $plain=$null; $payload=$null; $secure=$null }
