@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title BTC Quant OS - OKX DEMO
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_demo.ps1"
set "result=%ERRORLEVEL%"
if "%result%"=="2" echo Accesso annullato. Servizio dati disponibile.
if "%result%"=="0" echo OKX DEMO terminata. Verifica STOPPED_FLAT. Servizio dati disponibile.
if not "%result%"=="0" if not "%result%"=="2" echo Avvio o sessione interrotti. Leggi il messaggio sopra e verifica il conto DEMO prima di riprovare.
pause
exit /b %result%
