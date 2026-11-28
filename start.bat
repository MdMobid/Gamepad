@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   CouchPad - Phone Gamepads for FIFA (PC)
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create Python virtual environment. Make sure Python 3.10+ is installed.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" -c "import aiohttp, vgamepad, qrcode" 2>nul
if errorlevel 1 (
    echo Installing required Python packages...
    set "VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true"
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

sc query ViGEmBus >nul 2>&1
if errorlevel 1 (
    echo.
    echo [!] ViGEmBus driver is not installed yet.
    echo     Starting driver setup...
    powershell -ExecutionPolicy Bypass -File "%~dp0setup_driver.ps1"
)

echo.
echo Starting CouchPad server...
echo Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" server.py --open-host
pause
