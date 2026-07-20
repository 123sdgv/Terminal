#requires -Version 5.1
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Set-Location $PSScriptRoot

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host $Message -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor DarkCyan
}

function Get-PythonCommand {
    # 优先使用已存在虚拟环境
    $VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $VenvPython -PathType Leaf) {
        return @{
            FilePath = $VenvPython
            PrefixArgs = @()
            DisplayName = $VenvPython
        }
    }

    # Windows Python Launcher
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        foreach ($VersionArg in @("-3.13", "-3.12", "-3.11", "-3")) {
            try {
                $Output = & py.exe $VersionArg -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $Output) {
                    $Parts = $Output.Trim().Split(".")
                    if ([int]$Parts[0] -gt 3 -or ([int]$Parts[0] -eq 3 -and [int]$Parts[1] -ge 11)) {
                        return @{
                            FilePath = "py.exe"
                            PrefixArgs = @($VersionArg)
                            DisplayName = "py.exe $VersionArg"
                        }
                    }
                }
            }
            catch {}
        }
    }

    # 常规 python / python3
    foreach ($Name in @("python.exe", "python", "python3.exe", "python3")) {
        $Command = Get-Command $Name -ErrorAction SilentlyContinue
        if (-not $Command) {
            continue
        }

        try {
            $Output = & $Command.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -ne 0 -or -not $Output) {
                continue
            }

            $Parts = $Output.Trim().Split(".")
            $Major = [int]$Parts[0]
            $Minor = [int]$Parts[1]

            if ($Major -gt 3 -or ($Major -eq 3 -and $Minor -ge 11)) {
                return @{
                    FilePath = $Command.Source
                    PrefixArgs = @()
                    DisplayName = $Command.Source
                }
            }
        }
        catch {}
    }

    return $null
}

function Invoke-Python {
    param(
        [Parameter(Mandatory)][hashtable]$Python,
        [Parameter(Mandatory)][string[]]$Arguments
    )

    $AllArguments = @($Python.PrefixArgs) + $Arguments
    & $Python.FilePath @AllArguments

    if ($LASTEXITCODE -ne 0) {
        throw "Python 命令执行失败（退出码 $LASTEXITCODE）：$($Python.DisplayName) $($Arguments -join ' ')"
    }
}

Write-Step "检测 Python 3.11+"

$Python = Get-PythonCommand

if (-not $Python) {
    Write-Host "未检测到可用的 Python 3.11 或更高版本。" -ForegroundColor Red
    Write-Host ""
    Write-Host "请先在 PowerShell 中检查：" -ForegroundColor Yellow
    Write-Host "  python --version"
    Write-Host "  where.exe python"
    Write-Host ""
    Write-Host "安装 Python 时请勾选：Add Python to PATH。" -ForegroundColor Yellow
    exit 1
}

Write-Host "使用 Python：$($Python.DisplayName)" -ForegroundColor Green
Invoke-Python -Python $Python -Arguments @("-c", "import sys; print(sys.version)")

$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
    Write-Step "创建虚拟环境"
    Invoke-Python -Python $Python -Arguments @("-m", "venv", ".venv")
}

if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
    throw "虚拟环境创建失败：$VenvPython"
}

Write-Step "升级 pip"
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "pip 升级失败，退出码：$LASTEXITCODE"
}

Write-Step "安装后端与测试依赖"
& $VenvPython -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) {
    throw "依赖安装失败，退出码：$LASTEXITCODE"
}

Write-Step "运行后端测试"
& $VenvPython -m pytest -q
$TestExitCode = $LASTEXITCODE

Write-Host ""
if ($TestExitCode -eq 0) {
    Write-Host "后端测试全部通过。" -ForegroundColor Green
}
else {
    Write-Host "后端测试未全部通过，pytest 退出码：$TestExitCode" -ForegroundColor Red
}

exit $TestExitCode
