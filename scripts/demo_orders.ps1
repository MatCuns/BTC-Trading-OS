param(
    [Parameter(Mandatory=$true)][ValidateSet('Init','Status','Open','Reduce','Cancel')][string]$Action,
    [Parameter(Mandatory=$true)][ValidatePattern('^BTC-[A-Z0-9_-]{1,60}$')][string]$Instrument,
    [ValidatePattern('^[a-zA-Z0-9]{1,28}$')][string]$ClientId,
    [ValidatePattern('^[a-zA-Z0-9]{1,28}$')][string]$TargetId,
    [ValidateSet('buy','sell')][string]$Side,
    [string]$Quantity, [string]$LimitPrice, [string]$Stop, [string]$EdgeBps = '30',
    [switch]$Remember, [switch]$CheckStream
)
. "$PSScriptRoot\common.ps1"

function Expand-LocalSecret([securestring]$Value) {
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}

$vault = Join-Path $script:Runtime 'demo-credentials.dpapi.xml'
$secrets = @{}
$payload = @{instrument=$Instrument}
try {
    if ($CheckStream -and $Action -eq 'Status') { $payload.check_stream = $true }
    if ($Action -notin @('Init','Status')) {
        if (-not $ClientId) { throw 'Set -ClientId to a unique identifier and keep it for reconciliation.' }
        if ($Action -eq 'Cancel' -and -not $TargetId) { throw 'Cancel requires -TargetId.' }
        if ($Action -in @('Open','Reduce') -and (-not $Side -or -not $Quantity -or -not $LimitPrice)) { throw 'Set -Side, -Quantity and -LimitPrice.' }
        if ($Action -eq 'Open' -and -not $Stop) { throw 'An attached stop is required.' }
        Write-Host "OKX DEMO $Action $Instrument (client ID $ClientId)."
        if ((Read-Host 'Type OKX DEMO to submit this simulated operation') -cne 'OKX DEMO') { return }
        $payload.arm = 'OKX DEMO'
        $payload.intent = @{action=$Action.ToLowerInvariant();client_id=$ClientId;edge_bps=$EdgeBps}
        foreach ($entry in @{target_id=$TargetId;side=$Side;quantity=$Quantity;limit_price=$LimitPrice;stop=$Stop}.GetEnumerator()) {
            if ($entry.Value) { $payload.intent[$entry.Key] = $entry.Value }
        }
    }
    if (Test-Path -LiteralPath $vault) { $secrets = Import-Clixml -LiteralPath $vault }
    if (-not $secrets.ContainsKey('database')) { $secrets.database = Read-Host 'Separate PostgreSQL DEMO URL' -AsSecureString }
    $payload.database = Expand-LocalSecret $secrets.database
    if ($Action -ne 'Init') {
        $payload.credentials = @{}
        foreach ($entry in @{key='DEMO API key';secret='DEMO API secret';passphrase='DEMO passphrase'}.GetEnumerator()) {
            if (-not $secrets.ContainsKey($entry.Key)) { $secrets[$entry.Key] = Read-Host $entry.Value -AsSecureString }
            $payload.credentials[$entry.Key] = Expand-LocalSecret $secrets[$entry.Key]
        }
    }
    $payload | ConvertTo-Json -Compress -Depth 4 | & $script:Python -m btc_os.demo_cli
    if ($LASTEXITCODE -ne 0) { throw 'DEMO command failed. Read the redacted status above. Reconcile an unknown command using its original client ID.' }
    if ($Remember) {
        $secrets | Export-Clixml -LiteralPath $vault
        Protect-LocalFile $vault
    }
} finally {
    if ($payload.ContainsKey('credentials')) { $payload.credentials.Clear() }
    $payload.Clear()
    foreach ($secret in $secrets.Values) { if ($secret -is [securestring]) { $secret.Dispose() } }
    $secrets.Clear()
}
