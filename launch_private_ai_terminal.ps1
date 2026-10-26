#requires -Version 5.1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project Python was not found. Run install_private_ai_terminal.ps1 first."
}
Push-Location $Root
try {
    $env:PYTHONPATH = Join-Path $Root "src"
    $env:PYTHONUTF8 = "1"
    $env:PYTHONIOENCODING = "utf-8"
    & $Python -m private_ai_terminal.gui.launcher @args
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
