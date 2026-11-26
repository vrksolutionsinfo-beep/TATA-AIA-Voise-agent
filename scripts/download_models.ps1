param([ValidateSet("vosk","base","tiny","telugu-small")][string]$Recognizer="vosk")
$ErrorActionPreference="Stop"
Set-Location (Join-Path $PSScriptRoot "..")
foreach ($model in @("indic",$Recognizer)) {
    & .\.venv\Scripts\python.exe scripts\download_models.py $model
    if ($LASTEXITCODE -ne 0) { throw "Model installation failed for $model" }
}
