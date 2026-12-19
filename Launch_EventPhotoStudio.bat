@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

REM Fast path: already set up
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "app.py"
    exit /b 0
)

echo ==================================================
echo   Event Photo Studio - First-Time Setup
echo ==================================================
echo.

set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 --version >nul 2>&1
    if !errorlevel!==0 set "PY_CMD=py -3"
)

if not defined PY_CMD (
    where python >nul 2>&1
    if %errorlevel%==0 (
        python --version >nul 2>&1
        if !errorlevel!==0 set "PY_CMD=python"
    )
)

if not defined PY_CMD (
    echo Python 3 was not found on this PC.
    where winget >nul 2>&1
    if %errorlevel%==0 (
        echo Installing Python 3.12 via winget...
        winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
        if !errorlevel! neq 0 (
            echo.
            echo [ERROR] Automatic Python installation failed.
            echo Please install Python 3.11+ from https://www.python.org/downloads/
            echo Make sure to check "Add Python to PATH" during installation.
            pause
            exit /b 1
        )
        echo.
        echo Python installed! Please close this window and double-click Launch_EventPhotoStudio.bat again.
        pause
        exit /b 0
    ) else (
        echo [ERROR] Python 3 is required and winget is not available.
        echo Please install Python 3.11+ from https://www.python.org/downloads/
        echo Make sure to check "Add Python to PATH" during installation.
        pause
        exit /b 1
    )
)

echo Using Python: %PY_CMD%
echo Creating virtual environment (.venv)...
%PY_CMD% -m venv ".venv"
if %errorlevel% neq 0 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
)

echo Installing required packages (this may take a minute)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\pip.exe" install -r "requirements.txt"
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install dependencies from requirements.txt.
    pause
    exit /b 1
)

echo.
echo Setup complete! Launching Event Photo Studio...
start "" ".venv\Scripts\pythonw.exe" "app.py"
exit /b 0
