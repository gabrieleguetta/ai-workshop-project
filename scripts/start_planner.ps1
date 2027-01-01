param(
    [int]$Port = 8765,
    [ValidateSet('auto', 'codex', 'openrouter')][string]$Provider,
    [string]$Model = '',
    [string]$LaptopId,
    [string]$LogDirectory = ''
)
$ErrorActionPreference = 'Stop'
$plannerRoot = Split-Path -Parent $PSScriptRoot
$plannerPython = Join-Path $plannerRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $plannerPython)) {
    throw 'Create the project virtual environment and install requirements.txt first. See README.md.'
}
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location -LiteralPath $plannerRoot
$plannerArguments = @('web_app.py', '--port', $Port, '--open')
if ($Provider) { $plannerArguments += @('--provider', $Provider) }
if ($Model) { $plannerArguments += @('--model', $Model) }
if ($LaptopId) { $plannerArguments += @('--laptop-id', $LaptopId) }
if ($LogDirectory) { $plannerArguments += @('--log-dir', $LogDirectory) }
& $plannerPython @plannerArguments
exit $LASTEXITCODE
