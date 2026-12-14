@echo off
cd /d "%~dp0"
if not exist ".runtime" mkdir ".runtime"
echo STOP>".runtime\demo.stop"
echo DEMO stop requested. Keep the runner open until STOPPED_FLAT.
echo If offline, verify orders, position and stop directly on OKX DEMO.
pause
