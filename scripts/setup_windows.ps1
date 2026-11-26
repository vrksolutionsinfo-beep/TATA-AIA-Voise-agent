$ErrorActionPreference="Stop"
Set-Location (Join-Path $PSScriptRoot "..")
function CheckExit { if ($LASTEXITCODE -ne 0) { throw "Setup command failed ($LASTEXITCODE)." } }
& py -3.11 -c "import struct; assert struct.calcsize('P')==8, 'Install Python 3.11 x64'"
CheckExit
& py -3.11 -m venv .venv
CheckExit
$python=".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements-windows.txt
CheckExit
& .\scripts\download_models.ps1
& $python -m pip check
CheckExit
& $python -c "from app.speech import FemaleVoice,TeluguRecognizer; FemaleVoice(); TeluguRecognizer()"
CheckExit
foreach ($dir in @("cached_audio","artifacts/voice_samples","artifacts/test_reports","artifacts/benchmarks")) {
    New-Item -ItemType Directory -Force $dir | Out-Null
}
& $python -c "from app.storage import Repository; Repository()"
CheckExit
& $python -m pytest -q
CheckExit
& $python -m scripts.generate_voice_samples
CheckExit
& $python -m app.main
CheckExit
