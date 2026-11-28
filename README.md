# CouchPad — Use 3 Phones as Xbox Controllers for FIFA

Turn 1 to 4 phones (Android and/or iPhone) into wireless virtual **Xbox 360 (XInput)** controllers for local multiplayer games on Windows such as **FIFA / EA Sports FC**.

No app needs to be installed on your friends' phones — they just scan a QR code and play in Chrome or Safari.

## Quick Start

1. **Double-click `start.bat`** (or run `.venv\Scripts\python.exe server.py --open-host`).
2. On first run, if **ViGEmBus** (the free open-source Windows virtual Xbox controller driver) is not installed, `setup_driver.ps1` will install it via `winget` or open the official download page (`https://github.com/nefarius/ViGEmBus/releases/latest`).
3. Make sure your laptop and all 3 phones are on the **same Wi-Fi**, or turn on **Windows Mobile Hotspot** on your laptop (`Settings -> Network & internet -> Mobile hotspot`) and connect all 3 phones directly to it for lowest lag.
4. Scan the QR code on the **Host Dashboard** (`http://localhost:8080/host`) with each phone's camera, rotate phones to **landscape**, and launch FIFA!

## FIFA Controls Included

- **Left Stick**: Player movement (360° analog)
- **LT / LB**: Jockey / Switch Player
- **RT / RB**: Sprint / Finesse & Second-Man Press
- **A / B / X / Y**: Pass / Shoot / Lob / Through Ball
- **VIEW / PAUSE**: Back / Start
- **Pro Mode toggle** (top bar on phone): Reveals **Right Stick (Skill Moves)** and **D-Pad (Tactics)**

## Troubleshooting

- **Phones cannot load the page:** Allow Python through **Windows Defender Firewall** on Private networks when prompted, or right-click `allow_firewall.bat` → **Run as administrator**.
- **FIFA doesn't see controllers:** Verify the Host Dashboard shows `ViGEmBus Driver: Ready` and click **Pre-plug 3 Xbox Controllers** before opening FIFA's Select Sides screen.
- **High input lag:** Use 5 GHz Wi-Fi or Windows Mobile Hotspot directly on the laptop.

## CLI Options

```powershell
.venv\Scripts\python.exe server.py --port 8080 --open-host
.venv\Scripts\python.exe server.py --dry-run   # Test UI without ViGEmBus driver
```

## Complete Uninstall (Leave Nothing Behind)

Right-click `uninstall.bat` → **Run as administrator** (or run `uninstall.ps1` from an Administrator PowerShell), then delete this folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```

