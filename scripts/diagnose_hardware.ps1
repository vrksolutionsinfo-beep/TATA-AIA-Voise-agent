Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,TotalVisibleMemorySize,FreePhysicalMemory
Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors
Get-PSDrive -PSProvider FileSystem | Select-Object Name,Used,Free
Get-Command py,git,ffmpeg -ErrorAction SilentlyContinue | Select-Object Name,Source
Set-Location (Join-Path $PSScriptRoot "..")
if (Test-Path .\.venv\Scripts\python.exe) {
    & .\.venv\Scripts\python.exe -c "import platform,sounddevice as sd; print(platform.python_version(),platform.architecture()); print(sd.query_devices())"
}
if (Test-Path .\.venv\Scripts\python.exe) {
    & .\.venv\Scripts\python.exe -m pip check
    & .\.venv\Scripts\python.exe -c "from app.config import CFG; from app.speech import FemaleVoice,recognizer; print('Validating local models...'); FemaleVoice(); recognizer(CFG['stt']); print('Models ready')"
}
Write-Host "For a three-second microphone and speaker check, open test-headset.bat."
