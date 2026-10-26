@echo off
setlocal EnableExtensions
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\launch_private_ai_terminal.ps1"
exit /b %ERRORLEVEL%
