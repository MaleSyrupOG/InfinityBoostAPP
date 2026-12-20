"""Exercise Companion without the desktop tray, clipboard or a real game client."""
import asyncio
import base64
import json
from pathlib import Path
import time

import httpx
from companion_app import OrderCache, WSClient

SNAPSHOT = Path("/tmp/orders.ib")
HEALTH = Path("/tmp/last-sync")


class DemoCache(OrderCache):
    def update(self, orders):
        changed = super().update(orders)
        payload = self.get_compact_payload()
        assert len(json.loads(base64.b64decode(payload))) == len(orders)
        SNAPSHOT.write_text("[IBLive:1]" + payload, encoding="ascii")
        HEALTH.write_text(str(time.time()))
        return changed


class DemoClient(WSClient):
    def _push_to_wow(self):
        # The local addon payload stays in this container's tmpfs.
        print(f"Companion · {len(self._cache.get_all())} pedidos activos")


async def connect():
    async with httpx.AsyncClient(base_url="http://backend:8000", trust_env=False) as api:
        result = await api.post("/local/session/customer", headers={
            "Origin": "http://127.0.0.1:13000", "X-Local-Demo": "1",
        })
        token = result.raise_for_status().json()["access_token"]
    client = DemoClient({"api_url": "ws://backend:8000/ws/orders", "auth_token": token},
                        DemoCache(), lambda state: print(f"Companion · {state}"))
    # Periodically reconcile new orders, which don't yet generate a socket event.
    # Reconnect with a new demo session before the access token expires.
    async with asyncio.TaskGroup() as group:
        listener = group.create_task(client._connect_and_listen())
        for _ in range(48):
            await asyncio.sleep(15)
            if listener.done():
                return
            await client._fetch_and_update()
        listener.cancel()


async def run():
    while True:
        try:
            await connect()
        except Exception as error:
            print("Companion · Reconnecting", type(error).__name__)
        HEALTH.unlink(missing_ok=True)
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(run())
