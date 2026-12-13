@echo off
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\upgrade_r3.ps1"
if errorlevel 1 echo Upgrade interrupted. Keep the previous installation and read the message above.
pause
