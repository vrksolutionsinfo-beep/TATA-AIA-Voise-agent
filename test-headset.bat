@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m scripts.audio_check
pause
