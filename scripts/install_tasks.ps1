param([switch]$Remove, [switch]$Boot)
. "$PSScriptRoot\common.ps1"
$bootName = 'BTCQuantOS-PAPER-Watchdog'
if ($Boot) {
    if ($Remove) { Unregister-ScheduledTask -TaskName $bootName -Confirm:$false -ErrorAction SilentlyContinue; return }
    if (-not (Test-Path $script:Python) -or -not (Test-Path '.env')) { throw 'Complete START_PAPER.bat first.' }
    if (Get-ScheduledTask -TaskName $bootName -ErrorAction SilentlyContinue) { throw 'Boot task already exists.' }
    if (Get-ScheduledTask -TaskName 'BTCQuantOS-PAPER' -ErrorAction SilentlyContinue) { throw 'Remove the legacy logon task before installing the boot watchdog.' }
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $bootCredential = Get-Credential -UserName $identity -Message 'Windows account running PAPER at startup. Verify app folder and config are accessible to this account.'
    if (-not $bootCredential) { return }
    if ($bootCredential.UserName -ne $identity) { throw 'Install from the Windows account that runs this PAPER instance.' }
    $bootAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\watchdog.ps1`"" -WorkingDirectory $script:RepoRoot
    $bootTrigger = New-ScheduledTaskTrigger -AtStartup
    $bootSettings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 2)
    $bootPassword = $bootCredential.GetNetworkCredential().Password
    try {
        Register-ScheduledTask -TaskName $bootName -Action $bootAction -Trigger $bootTrigger -Settings $bootSettings -User $identity -Password $bootPassword -RunLevel Limited -Description 'Run the local PAPER watchdog at boot. An explicit stop pauses automatic recovery.' | Out-Null
    } finally { $bootPassword = $null }
    Write-Host 'Boot watchdog registered. Do not retain both boot and logon launchers.'
    return
}
$name = 'BTCQuantOS-PAPER'
if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue; return }
# Per-user interactive logon: no admin, password, SYSTEM account or public listener.
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { throw 'Task already exists. Use -Remove before replacing it.' }
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\start.ps1`"" -WorkingDirectory $script:RepoRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
try { Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Description 'Local PAPER only; kill switch remains on after restart.' | Out-Null } catch { Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue; throw }
Write-Host 'Per-user logon task installed. Rollback: scripts\install_tasks.ps1 -Remove. It requires user logon; unattended boot hardening belongs to R3.'
