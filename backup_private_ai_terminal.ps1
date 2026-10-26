#requires -Version 5.1
param(
    [string]$OutputDirectory = ""
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project Python was not found."
}
$Arguments = @("-m", "private_ai_terminal.distribution.launcher", "--project-root", $Root, "backup")
if ($OutputDirectory) {
    $Arguments += @("--output-dir", $OutputDirectory)
}
Push-Location $Root
try {
    $env:PYTHONUTF8 = "1"
    $env:PYTHONIOENCODING = "utf-8"
    & $Python @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
