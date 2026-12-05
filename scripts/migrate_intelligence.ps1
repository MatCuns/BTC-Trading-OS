. "$PSScriptRoot\common.ps1"
if (-not (Test-Path '.env')) { throw 'Existing local configuration required.' }
Write-Host 'R2 adds an intelligence schema. The existing PAPER database and historical records are retained.'
$adminInput = Read-Host 'PostgreSQL administrator [postgres]'
$admin = if ($adminInput) { $adminInput } else { 'postgres' }
$secure = Read-Host 'Administrator password (never saved)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    $payload = @{admin=$admin;password=$plain} | ConvertTo-Json -Compress
    $payload | & $script:Python -m btc_os.cli migrate-intel
    if ($LASTEXITCODE -ne 0) { throw 'Intelligence migration failed. Existing PAPER data was not replaced.' }
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    $plain = $null; $payload = $null; $secure = $null
}
