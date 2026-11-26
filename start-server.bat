@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run scripts\setup_windows_server.ps1 using PowerShell first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" server.py
if errorlevel 1 pause
