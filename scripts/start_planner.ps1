param([int]$Port = 8765, [string]$Model = 'gpt-6.1-sol')
$ErrorActionPreference = 'Stop'
$plannerRoot = Split-Path -Parent $PSScriptRoot
$plannerPython = Join-Path $plannerRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $plannerPython)) {
    throw 'Create the project virtual environment and install requirements.txt first. See README.md.'
}
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location -LiteralPath $plannerRoot
& $plannerPython 'web_app.py' '--provider' 'codex' '--model' $Model '--port' $Port '--open'
