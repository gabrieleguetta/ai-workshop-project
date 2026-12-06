param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$plannerRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $plannerRoot
& $Python '-m' 'venv' '.venv'
if ($LASTEXITCODE -ne 0) { throw 'Creating the virtual environment failed. Install Python 3.9 or later.' }
$plannerPython = Join-Path $plannerRoot '.venv/Scripts/python.exe'
& $plannerPython '-m' 'pip' 'install' '-r' 'requirements.txt'
if ($LASTEXITCODE -ne 0) { throw 'Installing requirements failed. Check Internet access.' }
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
Write-Host 'Dependencies installed. Configure .env for OpenRouter or sign in with codex login.'
Write-Host 'Then run: .venv/Scripts/python preflight.py --live --laptop-id L01'
