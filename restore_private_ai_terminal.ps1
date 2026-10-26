#requires -Version 5.1
param(
    [Parameter(Mandatory = $true)]
    [string]$PackagePath,
    [switch]$Apply
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project Python was not found."
}
$ResolvedPackage = (Resolve-Path -LiteralPath $PackagePath).Path
$Command = if ($Apply) { "restore-offline" } else { "restore-preflight" }
$Arguments = @("-m", "private_ai_terminal.distribution.launcher", "--project-root", $Root, $Command, $ResolvedPackage)
if ($Apply) {
    $Arguments += "--confirm-current-database"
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
