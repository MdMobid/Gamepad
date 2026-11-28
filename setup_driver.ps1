$ErrorActionPreference = "Stop"

Write-Host "Checking ViGEmBus virtual Xbox controller driver..." -ForegroundColor Cyan
$svc = Get-Service -Name "ViGEmBus" -ErrorAction SilentlyContinue

if ($svc) {
    Write-Host "ViGEmBus driver is already installed (Status: $($svc.Status))." -ForegroundColor Green
    exit 0
}

Write-Host "ViGEmBus driver not found. Attempting installation via winget..." -ForegroundColor Yellow
if (Get-Command winget -ErrorAction SilentlyContinue) {
    winget install --id Nefarius.ViGEmBus -e --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -eq 0) {
        Write-Host "ViGEmBus installed successfully!" -ForegroundColor Green
        exit 0
    }
}

$bundledMsi = Join-Path $PSScriptRoot ".venv\Lib\site-packages\vgamepad\win\vigem\install\x64\ViGEmBusSetup_x64.msi"
if (Test-Path $bundledMsi) {
    Write-Host "Launching bundled ViGEmBus installer..." -ForegroundColor Cyan
    $proc = Start-Process -FilePath "msiexec.exe" -ArgumentList "/i `"$bundledMsi`"" -Wait -PassThru
    if ($proc.ExitCode -eq 0) {
        Write-Host "ViGEmBus installed successfully!" -ForegroundColor Green
        exit 0
    }
}

Write-Host ""
Write-Host "Please download and run the latest ViGEmBus installer from:" -ForegroundColor White
Write-Host "https://github.com/nefarius/ViGEmBus/releases/latest" -ForegroundColor Cyan
Start-Process "https://github.com/nefarius/ViGEmBus/releases/latest"
exit 1
