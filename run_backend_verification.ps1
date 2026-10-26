#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$OutputDir = "",
    [string]$ReportPath = "",
    [string[]]$PytestArgs = @()
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Set-Location $PSScriptRoot

function Get-PythonCommand {
    $VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $VenvPython -PathType Leaf) {
        return @{ FilePath = $VenvPython; PrefixArgs = @(); DisplayName = $VenvPython }
    }

    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        foreach ($VersionArg in @("-3.13", "-3.12", "-3.11", "-3")) {
            try {
                $Output = & py.exe $VersionArg -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $Output) {
                    $Parts = $Output.Trim().Split(".")
                    if ([int]$Parts[0] -gt 3 -or ([int]$Parts[0] -eq 3 -and [int]$Parts[1] -ge 11)) {
                        return @{ FilePath = "py.exe"; PrefixArgs = @($VersionArg); DisplayName = "py.exe $VersionArg" }
                    }
                }
            }
            catch {
                continue
            }
        }
    }

    foreach ($Name in @("python.exe", "python", "python3.exe", "python3")) {
        $Command = Get-Command $Name -ErrorAction SilentlyContinue
        if (-not $Command) { continue }
        try {
            $Output = & $Command.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -ne 0 -or -not $Output) { continue }
            $Parts = $Output.Trim().Split(".")
            if ([int]$Parts[0] -gt 3 -or ([int]$Parts[0] -eq 3 -and [int]$Parts[1] -ge 11)) {
                return @{ FilePath = $Command.Source; PrefixArgs = @(); DisplayName = $Command.Source }
            }
        }
        catch {
            continue
        }
    }
    return $null
}

$Python = Get-PythonCommand
if (-not $Python) {
    throw "未检测到 Python 3.11 或更高版本。"
}

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $PreferredOutput = "D:\Documents\Downloads"
    if (Test-Path -LiteralPath "D:\" -PathType Container) {
        $OutputDir = $PreferredOutput
    }
    else {
        $OutputDir = Join-Path ([System.IO.Path]::GetTempPath()) "V42_VERIFY01"
    }
}
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

if ([string]::IsNullOrWhiteSpace($ReportPath)) {
    $Timestamp = [DateTime]::UtcNow.ToString("yyyyMMdd_HHmmss")
    $ReportPath = Join-Path $OutputDir "V42_BE_VERIFY01_R1_REPORT_$Timestamp.json"
}

$Arguments = @($Python.PrefixArgs) + @("scripts/run_verification.py", "--root", $PSScriptRoot, "--report", $ReportPath)
foreach ($Argument in $PytestArgs) {
    $Arguments += @("--pytest-arg", $Argument)
}

Write-Host "使用 Python：$($Python.DisplayName)" -ForegroundColor Cyan
Write-Host "验证报告：$ReportPath" -ForegroundColor Cyan
& $Python.FilePath @Arguments
$ExitCode = $LASTEXITCODE
if ($ExitCode -eq 0) {
    Write-Host "V42-BE-VERIFY-01-R1 验证通过。" -ForegroundColor Green
}
else {
    Write-Host "V42-BE-VERIFY-01-R1 验证失败，退出码：$ExitCode" -ForegroundColor Red
}
exit $ExitCode
