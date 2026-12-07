param([switch]$Apply, [ValidateRange(1,12)][int]$Batches = 1)
. "$PSScriptRoot\common.ps1"
if (-not $Apply) {
    & $script:Python -m btc_os.cli prune-market
} else {
    $account = Read-Host 'Local maintenance user [postgres]'
    if (-not $account) { $account = 'postgres' }
    $secret = Read-Host 'Password (used only for this maintenance process)' -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    try {
        $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
        @{admin=$account;password=$plain} | ConvertTo-Json -Compress |
            & $script:Python -m btc_os.cli prune-market --apply --batches $Batches
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        $plain = $null
        $secret.Dispose()
    }
}
if ($LASTEXITCODE -ne 0) { throw 'Market retention failed. Previously committed batches remain committed.' }
