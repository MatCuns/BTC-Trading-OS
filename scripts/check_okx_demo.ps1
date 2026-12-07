param([Parameter(Mandatory=$true)][ValidatePattern('^[A-Z0-9_-]{1,64}$')][string]$Instrument)
. "$PSScriptRoot\common.ps1"
function Read-DemoSecret([string]$label) {
    $secure = Read-Host $label -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        $secure.Dispose()
    }
}
Write-Host 'OKX EEA DEMO read-only probe. Use a demo key with Read permission.'
$demo = @{
    key = Read-DemoSecret 'DEMO API key'
    secret = Read-DemoSecret 'DEMO API secret'
    passphrase = Read-DemoSecret 'DEMO passphrase'
}
try {
    $demo | ConvertTo-Json -Compress | & $script:Python -m btc_os.cli check-okx-demo --instrument $Instrument
    if ($LASTEXITCODE -ne 0) { throw 'DEMO account probe failed. See the redacted status above.' }
} finally { $demo.Clear() }
