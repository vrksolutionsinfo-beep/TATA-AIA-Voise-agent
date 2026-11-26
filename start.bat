@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run scripts\setup_windows.ps1 using PowerShell first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.main %*
if errorlevel 1 pause
