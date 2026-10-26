#requires -Version 5.1
param(
    [ValidateSet("development", "production", "doctor")]
    [string]$Mode = "development"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Project virtual environment was not found. Use the approved environment setup gate first."
}

$env:PYTHONPATH = Join-Path $PSScriptRoot "src"
& $Python -m private_ai_terminal.cli.launcher --mode $Mode
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
