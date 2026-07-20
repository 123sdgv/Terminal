#requires -Version 5.1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "未找到虚拟环境。请先运行 run_backend_tests.ps1。"
}

& ".\.venv\Scripts\python.exe" -m uvicorn private_ai_terminal.main:app `
    --app-dir src `
    --host 127.0.0.1 `
    --port 8000 `
    --reload
