#requires -Version 5.1
param(
    [string]$PythonCommand = "python.exe"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$Wheelhouse = Join-Path $Root "wheelhouse"

Push-Location $Root
try {
    if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
        $Resolved = Get-Command $PythonCommand -ErrorAction SilentlyContinue
        if ($null -eq $Resolved) {
            throw "Python 3.11 or newer was not found as python.exe. Install Python and retry."
        }
        $VersionText = & $Resolved.Source -c "import sys; print('.'.join(map(str, sys.version_info[:3]))); raise SystemExit(0 if sys.version_info >= (3, 11) else 2)"
        if ($LASTEXITCODE -ne 0) {
            throw "Python 3.11 or newer is required. Found $VersionText"
        }
        & $Resolved.Source -m venv ".venv"
        if ($LASTEXITCODE -ne 0) {
            throw "Virtual environment creation failed."
        }
    }

    if (Test-Path -LiteralPath $Wheelhouse -PathType Container) {
        & $VenvPython -m pip install --no-index --find-links $Wheelhouse "private-ai-terminal==0.39.0"
    }
    elseif (Test-Path -LiteralPath (Join-Path $Root "pyproject.toml") -PathType Leaf) {
        & $VenvPython -m pip install -e "."
    }
    else {
        throw "Neither an offline wheelhouse nor a source checkout is available."
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Private AI Terminal installation failed."
    }

    $env:PYTHONUTF8 = "1"
    $env:PYTHONIOENCODING = "utf-8"
    & $VenvPython -m private_ai_terminal.distribution.launcher --project-root $Root first-run
    if ($LASTEXITCODE -ne 0) {
        throw "First-run initialization failed."
    }

    Write-Host "V42_DIST_INSTALL_OK"
    Write-Host "ROOT=$Root"
    Write-Host "PYTHON=$VenvPython"
}
finally {
    Pop-Location
}
