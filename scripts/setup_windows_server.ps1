$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create .venv" }
}

$python = ".\.venv\Scripts\python.exe"
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }

& $python -m pip install -r requirements-server.txt
if ($LASTEXITCODE -ne 0) { throw "requirements-server.txt install failed" }

& .\scripts\download_models.ps1
if ($LASTEXITCODE -ne 0) { throw "Model download failed" }

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    $token = & $python -c "import secrets; print(secrets.token_urlsafe(32))"
    (Get-Content ".env") -replace "replace-with-strong-random-token-at-least-32-chars", $token | Set-Content ".env"
    Write-Host "Created .env with a generated DURGA_ACCESS_TOKEN."
}

New-Item -ItemType Directory -Force -Path "data", "cached_audio", "artifacts\benchmarks" | Out-Null
& $python -m pytest tests/test_server.py -v
if ($LASTEXITCODE -ne 0) { throw "Server verification tests failed" }

Write-Host "Windows server setup complete. Run start-server.bat to launch Durga."
