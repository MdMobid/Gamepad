from __future__ import annotations

import argparse
import asyncio
import gc
import io
import json
import os
import socket
import subprocess
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import qrcode
import qrcode.image.svg
from aiohttp import WSMsgType, web

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
MAX_SLOTS = 4


def clamp(val: int, lo: int, hi: int) -> int:
    return lo if val < lo else (hi if val > hi else val)


def get_lan_urls(port: int) -> list[str]:
    """Return likely LAN / Hotspot URLs phones can use to reach this laptop."""
    ips: list[str] = []

    # Primary outbound interface IP
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass

    # All non-loopback IPv4 addresses on local interfaces
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    # Prioritize Windows Mobile Hotspot subnet (192.168.137.1) and standard LAN IPs
    def priority(ip: str) -> tuple[int, str]:
        if ip.startswith("192.168.137."):
            return (0, ip)
        if ip.startswith("192.168."):
            return (1, ip)
        if ip.startswith("10."):
            return (2, ip)
        return (3, ip)

    ips.sort(key=priority)
    if not ips:
        ips = ["127.0.0.1"]
    return [f"http://{ip}:{port}" for ip in ips]


class VirtualXboxDriver:
    """Wraps vgamepad with graceful fallback when ViGEmBus is missing or in dry-run."""

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.ready = False
        self.error: str | None = None
        self._vg: Any = None

        if dry_run:
            self.error = "Running in --dry-run mode (virtual Xbox controllers disabled)."
            return

        try:
            import vgamepad as vg  # noqa: PLC0415

            self._vg = vg
            self.ready = True
        except Exception as exc:
            self.error = str(exc)

    def create_controller(self, rumble_cb=None):
        if not self.ready or self._vg is None:
            return None
        pad = self._vg.VX360Gamepad()
        if rumble_cb is not None:
            try:
                pad.register_notification(rumble_cb)
            except Exception:
                pass
        return pad


@dataclass
class PlayerSlot:
    slot: int
    client_id: str | None = None
    ws: web.WebSocketResponse | None = None
    pad: Any = None
    buttons: int = 0
    lt: int = 0
    rt: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    latency_ms: int | None = None
    _last_rumble_sent: float = field(default=0.0, repr=False)

    @property
    def connected(self) -> bool:
        return self.ws is not None and not self.ws.closed

    @property
    def plugged(self) -> bool:
        return self.pad is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot": self.slot,
            "connected": self.connected,
            "plugged": self.plugged,
            "clientId": self.client_id,
            "buttons": self.buttons,
            "lt": self.lt,
            "rt": self.rt,
            "lx": self.lx,
            "ly": self.ly,
            "rx": self.rx,
            "ry": self.ry,
            "latencyMs": self.latency_ms,
        }

    def zero_inputs(self) -> None:
        self.buttons = 0
        self.lt = 0
        self.rt = 0
        self.lx = 0
        self.ly = 0
        self.rx = 0
        self.ry = 0
        if self.pad is not None:
            try:
                self.pad.reset()
                self.pad.update()
            except Exception:
                pass

    def apply_input(
        self,
        buttons: int,
        lt: int,
        rt: int,
        lx: int,
        ly: int,
        rx: int,
        ry: int,
    ) -> None:
        self.buttons = buttons & 0xFFFF
        self.lt = clamp(lt, 0, 255)
        self.rt = clamp(rt, 0, 255)
        self.lx = clamp(lx, -32768, 32767)
        self.ly = clamp(ly, -32768, 32767)
        self.rx = clamp(rx, -32768, 32767)
        self.ry = clamp(ry, -32768, 32767)

        if self.pad is not None:
            try:
                rep = self.pad.report
                rep.wButtons = self.buttons
                rep.bLeftTrigger = self.lt
                rep.bRightTrigger = self.rt
                rep.sThumbLX = self.lx
                rep.sThumbLY = self.ly
                rep.sThumbRX = self.rx
                rep.sThumbRY = self.ry
                self.pad.update()
            except Exception:
                pass


class CouchPadHub:
    def __init__(self, driver: VirtualXboxDriver, port: int) -> None:
        self.driver = driver
        self.port = port
        self.slots: dict[int, PlayerSlot] = {i: PlayerSlot(slot=i) for i in range(1, MAX_SLOTS + 1)}
        self.host_sockets: set[web.WebSocketResponse] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._cached_urls: list[str] = get_lan_urls(port)
        self._last_host_push: float = 0.0

    def ensure_plugged(self, slot_num: int) -> None:
        ps = self.slots[slot_num]
        if ps.pad is not None or not self.driver.ready:
            return

        def on_rumble(_client, _target, large_motor, small_motor, _led, _user_data):
            if self.loop is None or not ps.connected:
                return
            if large_motor == 0 and small_motor == 0:
                return
            now = self.loop.time()
            if now - ps._last_rumble_sent < 0.08:
                return
            ps._last_rumble_sent = now
            self.loop.call_soon_threadsafe(
                asyncio.create_task,
                self._send_json_safe(
                    ps.ws,
                    {"type": "rumble", "large": int(large_motor), "small": int(small_motor)},
                ),
            )

        ps.pad = self.driver.create_controller(rumble_cb=on_rumble)

    def unplug_slot(self, slot_num: int) -> None:
        ps = self.slots[slot_num]
        ps.zero_inputs()
        if ps.pad is not None:
            pad = ps.pad
            ps.pad = None
            del pad
            gc.collect()
        ps.client_id = None

    def public_slots(self) -> list[dict[str, Any]]:
        return [self.slots[i].to_dict() for i in range(1, MAX_SLOTS + 1)]

    def assign_slot(
        self,
        ws: web.WebSocketResponse,
        client_id: str,
        preferred_slot: int | None,
    ) -> PlayerSlot | None:
        # 1. Reclaim previous slot for this clientId if free or stale
        for ps in self.slots.values():
            if ps.client_id == client_id:
                if ps.ws is not None and ps.ws is not ws and not ps.ws.closed:
                    asyncio.create_task(ps.ws.close())
                ps.ws = ws
                self.ensure_plugged(ps.slot)
                return ps

        # 2. Preferred slot if currently unoccupied
        if preferred_slot in self.slots:
            ps = self.slots[preferred_slot]
            if not ps.connected and ps.client_id is None:
                ps.client_id = client_id
                ps.ws = ws
                self.ensure_plugged(ps.slot)
                return ps

        # 3. Lowest completely empty slot
        for ps in self.slots.values():
            if not ps.connected and ps.client_id is None:
                ps.client_id = client_id
                ps.ws = ws
                self.ensure_plugged(ps.slot)
                return ps

        # 4. Lowest offline slot whose previous phone left
        for ps in self.slots.values():
            if not ps.connected:
                ps.zero_inputs()
                ps.client_id = client_id
                ps.ws = ws
                self.ensure_plugged(ps.slot)
                return ps

        return None

    def switch_slot(self, current: PlayerSlot, target_slot: int) -> PlayerSlot | None:
        if target_slot not in self.slots or target_slot == current.slot:
            return current
        target = self.slots[target_slot]
        if target.connected:
            return None

        ws = current.ws
        client_id = current.client_id
        current.ws = None
        current.client_id = None
        current.zero_inputs()

        target.ws = ws
        target.client_id = client_id
        self.ensure_plugged(target.slot)
        return target

    async def _send_json_safe(self, ws: web.WebSocketResponse | None, data: dict[str, Any]) -> None:
        if ws is None or ws.closed:
            return
        try:
            await ws.send_json(data)
        except Exception:
            pass

    async def broadcast_state(self) -> None:
        self._cached_urls = get_lan_urls(self.port)
        slots_payload = self.public_slots()
        host_payload = {
            "type": "state",
            "driverReady": self.driver.ready,
            "driverError": self.driver.error,
            "dryRun": self.driver.dry_run,
            "urls": self._cached_urls,
            "slots": slots_payload,
        }
        stale_hosts: list[web.WebSocketResponse] = []
        for hws in list(self.host_sockets):
            if hws.closed:
                stale_hosts.append(hws)
                continue
            try:
                await hws.send_json(host_payload)
            except Exception:
                stale_hosts.append(hws)
        for hws in stale_hosts:
            self.host_sockets.discard(hws)

        # Notify connected phones of slot availability
        for ps in self.slots.values():
            if ps.connected:
                await self._send_json_safe(ps.ws, {"type": "slots", "slots": slots_payload})


def build_app(hub: CouchPadHub) -> web.Application:
    app = web.Application()

    async def index_handler(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC_DIR / "index.html")

    async def host_handler(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC_DIR / "host.html")

    async def qr_handler(request: web.Request) -> web.Response:
        url = request.query.get("url") or get_lan_urls(hub.port)[0]
        img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        return web.Response(body=buf.getvalue(), content_type="image/svg+xml")

    async def phone_ws_handler(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=15)
        await ws.prepare(request)
        hub.loop = asyncio.get_running_loop()

        assigned: PlayerSlot | None = None

        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue

                mtype = data.get("t") or data.get("type")

                if mtype == "i" and assigned is not None:
                    assigned.apply_input(
                        int(data.get("b", 0)),
                        int(data.get("lt", 0)),
                        int(data.get("rt", 0)),
                        int(data.get("lx", 0)),
                        int(data.get("ly", 0)),
                        int(data.get("rx", 0)),
                        int(data.get("ry", 0)),
                    )
                    # Push live updates to host dashboard when buttons change
                    await hub.broadcast_state_to_hosts_only()
                elif mtype == "ping":
                    await ws.send_json({"type": "pong", "ts": data.get("ts", 0)})
                elif mtype == "join":
                    client_id = str(data.get("clientId") or "")[:64]
                    if not client_id:
                        client_id = f"anon-{id(ws)}"
                    pref = data.get("preferredSlot")
                    pref_int = int(pref) if isinstance(pref, (int, float)) else None

                    assigned = hub.assign_slot(ws, client_id, pref_int)
                    if assigned is None:
                        await ws.send_json({"type": "error", "message": "All 4 slots are full"})
                    else:
                        await ws.send_json(
                            {
                                "type": "assigned",
                                "slot": assigned.slot,
                                "driverReady": hub.driver.ready,
                                "slots": hub.public_slots(),
                            }
                        )
                        await hub.broadcast_state()
                elif mtype == "switch_slot" and assigned is not None:
                    target_slot = int(data.get("slot", 0))
                    new_slot = hub.switch_slot(assigned, target_slot)
                    if new_slot is None:
                        await ws.send_json({"type": "error", "message": f"Player {target_slot} is busy"})
                    else:
                        assigned = new_slot
                        await ws.send_json(
                            {
                                "type": "assigned",
                                "slot": assigned.slot,
                                "driverReady": hub.driver.ready,
                                "slots": hub.public_slots(),
                            }
                        )
                        await hub.broadcast_state()
                elif mtype == "leave" and assigned is not None:
                    slot_num = assigned.slot
                    assigned.ws = None
                    hub.unplug_slot(slot_num)
                    assigned = None
                    await ws.send_json({"type": "kicked"})
                    await hub.broadcast_state()
        finally:
            if assigned is not None and assigned.ws is ws:
                assigned.ws = None
                assigned.zero_inputs()
                await hub.broadcast_state()

        return ws

    async def host_ws_handler(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=15)
        await ws.prepare(request)
        hub.loop = asyncio.get_running_loop()
        hub.host_sockets.add(ws)
        await hub.broadcast_state()

        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue

                mtype = data.get("type")
                if mtype == "kick":
                    slot_num = int(data.get("slot", 0))
                    if slot_num in hub.slots:
                        ps = hub.slots[slot_num]
                        old_ws = ps.ws
                        ps.ws = None
                        hub.unplug_slot(slot_num)
                        if old_ws is not None and not old_ws.closed:
                            await hub._send_json_safe(old_ws, {"type": "kicked"})
                            await old_ws.close()
                        await hub.broadcast_state()
                elif mtype == "plug_count":
                    count = clamp(int(data.get("count", 3)), 1, MAX_SLOTS)
                    for i in range(1, count + 1):
                        hub.ensure_plugged(i)
                    await hub.broadcast_state()
                elif mtype == "reset_all":
                    for i in range(1, MAX_SLOTS + 1):
                        ps = hub.slots[i]
                        old_ws = ps.ws
                        ps.ws = None
                        hub.unplug_slot(i)
                        if old_ws is not None and not old_ws.closed:
                            await hub._send_json_safe(old_ws, {"type": "kicked"})
                            await old_ws.close()
                    await hub.broadcast_state()
        finally:
            hub.host_sockets.discard(ws)

        return ws

    # Attach helper method for lightweight host-only telemetry updates
    async def broadcast_state_to_hosts_only() -> None:
        if not hub.host_sockets:
            return
        loop = asyncio.get_running_loop()
        now = loop.time()
        if now - hub._last_host_push < 0.05:
            return
        hub._last_host_push = now
        host_payload = {
            "type": "state",
            "driverReady": hub.driver.ready,
            "driverError": hub.driver.error,
            "dryRun": hub.driver.dry_run,
            "urls": hub._cached_urls,
            "slots": hub.public_slots(),
        }
        stale: list[web.WebSocketResponse] = []
        for hws in list(hub.host_sockets):
            if hws.closed:
                stale.append(hws)
                continue
            try:
                await hws.send_json(host_payload)
            except Exception:
                stale.append(hws)
        for hws in stale:
            hub.host_sockets.discard(hws)

    hub.broadcast_state_to_hosts_only = broadcast_state_to_hosts_only  # type: ignore[attr-defined]

    app.router.add_get("/", index_handler)
    app.router.add_get("/host", host_handler)
    app.router.add_get("/qr.svg", qr_handler)
    app.router.add_get("/ws", phone_ws_handler)
    app.router.add_get("/ws/host", host_ws_handler)
    app.router.add_static("/static/", STATIC_DIR)
    return app


def print_banner(urls: list[str], port: int, driver: VirtualXboxDriver) -> None:
    primary = urls[0]
    print("\n========================================================")
    print("  CouchPad — FIFA Phone Gamepad Server")
    print("========================================================")
    if driver.ready:
        print("  ViGEmBus Driver : READY (Virtual Xbox 360 enabled)")
    elif driver.dry_run:
        print("  ViGEmBus Driver : DRY-RUN MODE")
    else:
        print("  ViGEmBus Driver : MISSING! FIFA won't see controllers.")
        print("  Fix: Run setup_driver.ps1 (or winget install Nefarius.ViGEmBus)")
    print(f"  Host Dashboard  : http://localhost:{port}/host")
    print("  Phone URLs      :")
    for u in urls:
        print(f"    -> {u}")
    print("\n  Scan this QR code from each phone's camera:")
    qr = qrcode.QRCode(border=1)
    qr.add_data(primary)
    qr.make(fit=True)
    qr.print_ascii(invert=True)
    print("========================================================\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="CouchPad — Turn phones into Xbox 360 gamepads for FIFA")
    parser.add_argument("--port", type=int, default=8080, help="HTTP/WebSocket port (default: 8080)")
    parser.add_argument("--dry-run", action="store_true", help="Run without ViGEmBus driver for UI testing")
    parser.add_argument("--open-host", action="store_true", help="Open Host Dashboard in default browser")
    args = parser.parse_args()

    driver = VirtualXboxDriver(dry_run=args.dry_run)
    hub = CouchPadHub(driver=driver, port=args.port)
    app = build_app(hub)

    urls = get_lan_urls(args.port)
    print_banner(urls, args.port, driver)

    if args.open_host:
        webbrowser.open(f"http://localhost:{args.port}/host")

    web.run_app(app, host="0.0.0.0", port=args.port, print=None)


if __name__ == "__main__":
    main()
