@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "LOG=%~dp0setup_stage2_windows.log"
>"%LOG%" echo Stage 2 setup started at %DATE% %TIME%

echo ================================================
echo Private AI Terminal - Stage 2 Setup
echo Folder: %CD%
echo Log: %LOG%
echo ================================================
echo.

if not exist ".env" (
  echo ERROR: .env was not found in this folder.
  echo Copy .env from private_ai_terminal_frontend_cleanup_stage1 first.
  echo.
  echo Example PowerShell command:
  echo Copy-Item "D:\various-projects\Terminal\private_ai_terminal_frontend_cleanup_stage1\.env" ".\.env"
  echo.
  echo ERROR: missing .env>>"%LOG%"
  goto :FAILED
)

if exist ".venv\Scripts\python.exe" goto :INSTALL

py -3.11 --version >>"%LOG%" 2>&1
if not errorlevel 1 goto :CREATE_WITH_PY

python --version >>"%LOG%" 2>&1
if not errorlevel 1 goto :CREATE_WITH_PYTHON

echo ERROR: Python was not found.
echo Install Python 3.11 or 3.12 and enable "Add Python to PATH".
echo ERROR: Python launcher not found>>"%LOG%"
goto :FAILED

:CREATE_WITH_PY
echo Creating virtual environment with py -3.11...
py -3.11 -m venv .venv >>"%LOG%" 2>&1
if errorlevel 1 goto :VENV_FAILED
goto :INSTALL

:CREATE_WITH_PYTHON
echo Creating virtual environment with python...
python -m venv .venv >>"%LOG%" 2>&1
if errorlevel 1 goto :VENV_FAILED
goto :INSTALL

:VENV_FAILED
echo ERROR: Failed to create .venv.
echo See setup_stage2_windows.log for details.
goto :FAILED

:INSTALL
echo Updating pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip >>"%LOG%" 2>&1
if errorlevel 1 goto :PIP_FAILED

echo Installing project dependencies...
".venv\Scripts\python.exe" -m pip install -e ".[dev]" >>"%LOG%" 2>&1
if errorlevel 1 goto :PIP_FAILED

echo Upgrading database...
".venv\Scripts\python.exe" scripts\db_manage.py upgrade >>"%LOG%" 2>&1
if errorlevel 1 goto :DB_FAILED

echo.
echo SETUP COMPLETED SUCCESSFULLY.
echo You can now double-click start_stage2_windows.bat.
echo.
>>"%LOG%" echo Setup completed successfully at %DATE% %TIME%
pause
exit /b 0

:PIP_FAILED
echo ERROR: Dependency installation failed.
echo See setup_stage2_windows.log for details.
goto :FAILED

:DB_FAILED
echo ERROR: Database upgrade failed.
echo See setup_stage2_windows.log for details.
goto :FAILED

:FAILED
echo.
echo Setup did not finish. The window will stay open.
echo Send setup_stage2_windows.log when asking for help.
echo.
pause
exit /b 1
