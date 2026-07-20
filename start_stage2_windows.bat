@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".env" (
  echo ERROR: .env was not found.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo ERROR: Stage 2 is not installed yet.
  echo Run setup_stage2_windows.bat first.
  pause
  exit /b 1
)

start "" cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8000/"
".venv\Scripts\python.exe" scripts\run_dev.py

if errorlevel 1 (
  echo.
  echo ERROR: The server stopped with an error.
  pause
)
