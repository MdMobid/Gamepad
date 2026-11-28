@echo off
setlocal
cd /d "%~dp0"
net session >nul 2>&1
if errorlevel 1 (
    echo [!] Administrator permission is recommended to remove the firewall rule and ViGEmBus driver.
    echo     Right-click uninstall.bat and choose "Run as administrator".
    echo.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1"
echo.
pause
