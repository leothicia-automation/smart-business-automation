Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $repoRoot

$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Environnement virtuel introuvable : $venvPython"
}

$env:OLLAMA_MODEL = "llama3.2:latest"
$env:PYTHONUNBUFFERED = "1"

Write-Host "Démarrage SmartLead AI Pro (modèle: $env:OLLAMA_MODEL)..." -ForegroundColor Cyan
& $venvPython -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
