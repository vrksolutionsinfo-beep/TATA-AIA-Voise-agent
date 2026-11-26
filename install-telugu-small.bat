@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Open install.bat first.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts\download_models.ps1 -Recognizer telugu-small
if errorlevel 1 (
  pause
  exit /b 1
)
echo Select telugu-small in Audio and preview before starting the voice session.
pause
