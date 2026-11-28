@echo off
setlocal
cd /d "%~dp0"
net session >nul 2>&1
if errorlevel 1 (
    echo [!] Administrator permission is required to add a Windows Firewall rule.
    echo     Right-click allow_firewall.bat and choose "Run as administrator".
    echo.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0allow_firewall.ps1"
echo.
pause
