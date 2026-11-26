@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts\setup_windows.ps1
if errorlevel 1 pause
