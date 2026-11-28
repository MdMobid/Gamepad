param(
    [int]$Port = 8080
)

$ruleName = "CouchPad FIFA Gamepad Server (TCP $Port)"
$existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
if ($existing) {
    Remove-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
}

Write-Host "Adding Windows Firewall rule for TCP port $Port (LocalSubnet on Private & Public networks)..." -ForegroundColor Cyan
New-NetFirewallRule -DisplayName $ruleName `
    -Direction Inbound `
    -Protocol TCP `
    -LocalPort $Port `
    -RemoteAddress LocalSubnet `
    -Action Allow `
    -Profile Private,Public
Write-Host "Done! Phones on Wi-Fi, Windows Mobile Hotspot, or USB Tethering can now connect to port $Port." -ForegroundColor Green
