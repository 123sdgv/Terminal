#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$OutputDir = "",
    [string]$ReportPath = "",
    [string[]]$PytestArgs = @()
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Verifier = Join-Path $PSScriptRoot "run_backend_verification.ps1"
if (-not (Test-Path -LiteralPath $Verifier -PathType Leaf)) {
    throw "缺少统一验证入口：$Verifier"
}

& $Verifier -OutputDir $OutputDir -ReportPath $ReportPath -PytestArgs $PytestArgs
exit $LASTEXITCODE
