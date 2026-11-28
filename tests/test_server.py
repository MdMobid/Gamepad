import unittest
from aiohttp.test_utils import AioHTTPTestCase

import server


class CouchPadServerTests(AioHTTPTestCase):
    async def get_application(self):
        driver = server.VirtualXboxDriver(dry_run=True)
        self.hub = server.CouchPadHub(driver=driver, port=8080)
        return server.build_app(self.hub)

    async def test_http_endpoints(self):
        resp = await self.client.get("/")
        self.assertEqual(resp.status, 200)
        text = await resp.text()
        self.assertIn("CouchPad", text)

        host_resp = await self.client.get("/host")
        self.assertEqual(host_resp.status, 200)
        host_text = await host_resp.text()
        self.assertIn("CouchPad Host Dashboard", host_text)

        qr_resp = await self.client.get("/qr.svg?url=http://192.168.1.50:8080")
        self.assertEqual(qr_resp.status, 200)
        self.assertEqual(qr_resp.content_type, "image/svg+xml")
        qr_body = await qr_resp.text()
        self.assertIn("<svg", qr_body)

    async def test_three_phones_join_input_and_host_kick(self):
        host_ws = await self.client.ws_connect("/ws/host")
        initial_state = await host_ws.receive_json()
        self.assertEqual(initial_state["type"], "state")
        self.assertEqual(len(initial_state["slots"]), 4)

        phones = []
        assigned_slots = []
        for idx in range(1, 4):
            ws = await self.client.ws_connect("/ws")
            await ws.send_json({"type": "join", "clientId": f"phone-{idx}"})
            msg = await ws.receive_json()
            self.assertEqual(msg["type"], "assigned")
            assigned_slots.append(msg["slot"])
            phones.append(ws)

        self.assertEqual(assigned_slots, [1, 2, 3])

        # Phone 2 sends Sprint (RT=255), Pass (A=0x1000), and Left Stick right
        await phones[1].send_json({
            "t": "i",
            "b": 0x1000,
            "lt": 0,
            "rt": 255,
            "lx": 32767,
            "ly": 0,
            "rx": 0,
            "ry": 0,
        })

        # Ping test on Phone 1
        await phones[0].send_json({"type": "ping", "ts": 12345})
        while True:
            pmsg = await phones[0].receive_json()
            if pmsg.get("type") == "pong":
                self.assertEqual(pmsg["ts"], 12345)
                break

        self.assertEqual(self.hub.slots[2].buttons, 0x1000)
        self.assertEqual(self.hub.slots[2].rt, 255)
        self.assertEqual(self.hub.slots[2].lx, 32767)

        # Host kicks Player 2
        await host_ws.send_json({"type": "kick", "slot": 2})
        while True:
            kmsg = await phones[1].receive_json()
            if kmsg.get("type") == "kicked":
                break

        self.assertFalse(self.hub.slots[2].connected)
        self.assertEqual(self.hub.slots[2].buttons, 0)

        for ws in phones:
            await ws.close()
        await host_ws.close()


if __name__ == "__main__":
    unittest.main()
