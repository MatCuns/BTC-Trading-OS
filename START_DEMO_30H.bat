@echo off
cd /d "%~dp0"
title BTC Quant OS - OKX DEMO automatic trading
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_demo.ps1"
if errorlevel 1 (
  echo DEMO interrupted. Verify the DEMO account and protective stops before restarting.
  pause
  exit /b 1
)
echo OKX DEMO stopped flat. Local data service remains available.
pause
