@echo off
setlocal
cd /d "%~dp0" || exit /b 1
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop.ps1"
set "PaperStopExitCode=%ERRORLEVEL%"
if not "%PaperStopExitCode%"=="0" echo PAPER stop failed. Read the message above.
pause
exit /b %PaperStopExitCode%
