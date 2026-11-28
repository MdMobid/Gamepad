param(
    [switch]$KeepProjectFiles
)

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  CouchPad - Complete Uninstall" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# 1. Remove Windows Firewall rules added by allow_firewall.ps1 or Windows Firewall popup for .venv\Scripts\python.exe
Write-Host "[1/4] Checking Windows Firewall rules..." -ForegroundColor Yellow
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$fwRules = @()
$fwRules += Get-NetFirewallRule -DisplayName "CouchPad FIFA Gamepad Server*" -ErrorAction SilentlyContinue
$fwRules += Get-NetFirewallApplicationFilter -Program $venvPython -ErrorAction SilentlyContinue |
    Get-NetFirewallRule -ErrorAction SilentlyContinue
$fwRules = $fwRules | Where-Object { $_ } | Sort-Object -Property Name -Unique
if ($fwRules.Count -gt 0) {
    try {
        $fwRules | Remove-NetFirewallRule -ErrorAction Stop
        Write-Host "  Removed $($fwRules.Count) CouchPad firewall rule(s)." -ForegroundColor Green
    } catch {
        Write-Host "  Could not remove firewall rule(s) (try running uninstall.bat as Administrator): $_" -ForegroundColor Red
    }
} else {
    Write-Host "  No CouchPad firewall rules found." -ForegroundColor DarkGray
}

# 2. Uninstall ViGEmBus driver (installed by setup_driver.ps1)
Write-Host "[2/4] Checking ViGEmBus driver..." -ForegroundColor Yellow
$uninstallKeys = @(
    "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*"
)
$vigemEntry = Get-ItemProperty $uninstallKeys -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -like "*ViGEm*" -or $_.DisplayName -like "*Virtual Gamepad Emulation Bus*" } |
    Select-Object -First 1

if ($vigemEntry) {
    Write-Host "  Found: $($vigemEntry.DisplayName)" -ForegroundColor Cyan
    $uninstalled = $false
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget uninstall --id Nefarius.ViGEmBus -e --accept-source-agreements 2>$null
        if ($LASTEXITCODE -eq 0) {
            $uninstalled = $true
        }
    }
    if (-not $uninstalled -and $vigemEntry.PSChildName -match '^\{[0-9A-Fa-f-]+\}$') {
        $proc = Start-Process -FilePath "msiexec.exe" -ArgumentList "/x $($vigemEntry.PSChildName) /qb" -Wait -PassThru
        if ($proc.ExitCode -eq 0) {
            $uninstalled = $true
        }
    }
    if ($uninstalled) {
        Write-Host "  ViGEmBus driver uninstalled." -ForegroundColor Green
    } else {
        Write-Host "  Could not auto-uninstall ViGEmBus. Remove it via Windows Settings -> Installed apps -> Nefarius Virtual Gamepad Emulation Bus Driver." -ForegroundColor Red
    }
} else {
    Write-Host "  ViGEmBus driver is not installed." -ForegroundColor DarkGray
}

# 3. Purge pip download cache & local Python virtual environment (.venv)
Write-Host "[3/4] Removing Python virtual environment (.venv) and caches..." -ForegroundColor Yellow
if (Test-Path $venvPython) {
    & $venvPython -m pip cache purge 2>$null | Out-Null
}
$venvDir = Join-Path $PSScriptRoot ".venv"
if (Test-Path $venvDir) {
    Remove-Item -Recurse -Force $venvDir
    Write-Host "  Removed .venv folder." -ForegroundColor Green
}
Get-ChildItem -Path $PSScriptRoot -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

# 4. Instructions / optional project cleanup
Write-Host "[4/4] Done!" -ForegroundColor Green
if (-not $KeepProjectFiles) {
    Write-Host ""
    Write-Host "Everything installed by CouchPad (firewall rule, ViGEmBus driver, .venv, pip cache) has been removed." -ForegroundColor Cyan
    Write-Host "You can now delete this folder: $PSScriptRoot" -ForegroundColor White
}
