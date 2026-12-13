@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run UPGRADE_R3.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\paper_trial.py
if errorlevel 1 echo Trial interrupted. Previous samples are preserved.
pause
