@echo off
setlocal EnableExtensions
title Private AI Terminal (lite)
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto run

echo [setup] First run: preparing the Python environment. This takes a minute...
where python >nul 2>&1
if errorlevel 1 goto nopython
python -m venv .venv
if errorlevel 1 goto nopython
if exist "wheelhouse\" ".venv\Scripts\python.exe" -m pip install --no-index --find-links wheelhouse fastapi uvicorn pydantic-settings && goto run
".venv\Scripts\python.exe" -m pip install "fastapi>=0.110,<1.0" "uvicorn>=0.27,<1.0" "pydantic-settings>=2.0,<3.0"
if errorlevel 1 goto pipfail

:run
set "PYTHONPATH=%~dp0src"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
".venv\Scripts\python.exe" scripts\db_manage.py init >nul
if errorlevel 1 goto dbfail
echo.
echo   Private AI Terminal (lite) is starting. Your browser will open by itself.
echo   Keep this window open while you chat. Close it to stop.
echo   Address: http://127.0.0.1:8000/lite
echo.
".venv\Scripts\python.exe" -m private_ai_terminal.gui.launcher --path /lite
echo.
echo   Stopped. If it says "address already in use", it is already running:
echo   just open http://127.0.0.1:8000/lite in your browser.
goto end

:nopython
echo.
echo   Python was not found. Install Python 3.11 or newer from https://www.python.org/downloads/
echo   and tick "Add python.exe to PATH" in the installer, then double-click this file again.
goto end

:pipfail
echo.
echo   Could not download the three packages it needs (fastapi, uvicorn, pydantic-settings).
echo   Check your network, then double-click this file again.
rmdir /s /q .venv >nul 2>&1
goto end

:dbfail
echo.
echo   Could not prepare the database. Run this to see why:
echo   .venv\Scripts\python.exe scripts\db_manage.py init
goto end

:end
echo.
pause
