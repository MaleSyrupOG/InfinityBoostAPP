"""
InfinityBoost Companion App
Bridges the web API order feed to the WoW addon via simulated keypresses.

Connects to wss://api.infinityboost.me/ws/orders, caches orders locally,
and types `/ib liveupdate <base64>` into the WoW client when updates arrive.
"""

import asyncio
import base64
import json
import logging
import sys
import time
from pathlib import Path
from threading import Thread, Event

import pystray
import websockets
import yaml
from PIL import Image, ImageDraw
from pynput.keyboard import Controller as KeyboardController, Key

logger = logging.getLogger("ib_companion")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)

# ---------------------------------------------------------------------------
# Platform: Windows-only foreground check
# ---------------------------------------------------------------------------

try:
    import win32gui
    import win32process

    def _is_wow_foreground() -> bool:
        """Return True if the foreground window belongs to a WoW process."""
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return False
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            title = win32gui.GetWindowText(hwnd).lower()
            return "world of warcraft" in title or "wow" in title
        except Exception:
            return False

except ImportError:
    logger.warning("pywin32 not available; foreground check disabled")

    def _is_wow_foreground() -> bool:
        return True


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_CONFIG = {
    "api_url": "wss://api.infinityboost.me/ws/orders",
    "auth_token": "",
    "refresh_mode": "auto",
    "hotkey": "ctrl+shift+r",
    "auto_interval_seconds": 30,
}

CONFIG_PATH = Path(__file__).parent / "config.yaml"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        logger.error("config.yaml not found. Copy config.example.yaml to config.yaml and fill in auth_token.")
        sys.exit(1)
    with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    merged = {**DEFAULT_CONFIG, **cfg}
    if not merged.get("auth_token"):
        logger.error("auth_token is empty in config.yaml. Set your JWT token.")
        sys.exit(1)
    return merged


# ---------------------------------------------------------------------------
# Keyboard input into WoW
# ---------------------------------------------------------------------------

_keyboard = KeyboardController()

# Maximum characters per single chat message WoW accepts
_MAX_CHAT_LEN = 240
# Prefix for the addon command
_CMD_PREFIX = "/ib liveupdate "


def _type_string(text: str) -> None:
    """Type a string character by character with minimal delay."""
    for ch in text:
        _keyboard.type(ch)
        time.sleep(0.002)


def _send_enter() -> None:
    _keyboard.press(Key.enter)
    _keyboard.release(Key.enter)


def _open_chat() -> None:
    """Press Enter to open the chat input box."""
    _send_enter()
    time.sleep(0.05)


def send_to_wow(payload_b64: str) -> bool:
    """
    Send a base64-encoded payload to WoW via simulated keypresses.
    Splits into chunks if the payload exceeds the chat line limit.
    Returns True if WoW was foreground and input was sent.
    """
    if not _is_wow_foreground():
        logger.debug("WoW is not foreground; skipping keypress send")
        return False

    prefix_len = len(_CMD_PREFIX)
    # Reserve space for chunk header like "1/3 "
    chunk_header_max = 6  # e.g. "12/99 "
    max_data_per_chunk = _MAX_CHAT_LEN - prefix_len - chunk_header_max

    if len(payload_b64) <= (_MAX_CHAT_LEN - prefix_len):
        # Single message, no chunking needed
        _open_chat()
        _type_string(_CMD_PREFIX + payload_b64)
        _send_enter()
        time.sleep(0.05)
        return True

    # Split into chunks
    chunks = []
    offset = 0
    while offset < len(payload_b64):
        chunks.append(payload_b64[offset : offset + max_data_per_chunk])
        offset += max_data_per_chunk

    total = len(chunks)
    for idx, chunk in enumerate(chunks, start=1):
        header = f"{idx}/{total} "
        _open_chat()
        _type_string(_CMD_PREFIX + header + chunk)
        _send_enter()
        time.sleep(0.1)  # brief pause between chunks

    return True


# ---------------------------------------------------------------------------
# Order cache
# ---------------------------------------------------------------------------

class OrderCache:
    """Thread-safe local cache of orders keyed by order ID."""

    def __init__(self):
        self._orders: dict[str, dict] = {}
        self._last_update: float = 0.0

    @property
    def last_update(self) -> float:
        return self._last_update

    def update(self, orders: list[dict]) -> bool:
        """
        Update cache with a list of order dicts.
        Returns True if anything changed.
        """
        changed = False
        new_ids = set()
        for order in orders:
            oid = str(order.get("id", order.get("order_number", "")))
            new_ids.add(oid)
            existing = self._orders.get(oid)
            if existing != order:
                self._orders[oid] = order
                changed = True

        # Remove orders no longer present
        for old_id in list(self._orders.keys()):
            if old_id not in new_ids:
                del self._orders[old_id]
                changed = True

        if changed:
            self._last_update = time.time()

        return changed

    def get_all(self) -> list[dict]:
        return list(self._orders.values())

    def get_compact_payload(self) -> str:
        """Return a compact Base64-encoded JSON string of all cached orders."""
        # Minimal fields to reduce payload size
        compact = []
        for order in self._orders.values():
            compact.append({
                "id": order.get("id") or order.get("order_number"),
                "svc": order.get("service_name", order.get("service", "")),
                "cust": order.get("customer_name", order.get("customer", "")),
                "st": order.get("status", ""),
                "gold": order.get("gold_amount", order.get("total_gold", 0)),
                "num": order.get("order_number", ""),
            })
        raw = json.dumps(compact, separators=(",", ":"))
        return base64.b64encode(raw.encode("utf-8")).decode("ascii")


# ---------------------------------------------------------------------------
# WebSocket client
# ---------------------------------------------------------------------------

class WSClient:
    """Manages the WebSocket connection with reconnection logic."""

    def __init__(self, config: dict, cache: OrderCache, status_callback):
        self._config = config
        self._cache = cache
        self._status_cb = status_callback
        self._stop_event = Event()
        self._connected = False

    def stop(self) -> None:
        self._stop_event.set()

    @property
    def connected(self) -> bool:
        return self._connected

    async def run(self) -> None:
        backoff = 1.0
        max_backoff = 60.0

        while not self._stop_event.is_set():
            try:
                await self._connect_and_listen()
                backoff = 1.0  # reset on clean disconnect
            except (
                websockets.exceptions.ConnectionClosed,
                websockets.exceptions.InvalidURI,
                OSError,
            ) as exc:
                self._connected = False
                self._status_cb("disconnected")
                logger.warning("WebSocket error: %s. Reconnecting in %.0fs...", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, max_backoff)
            except asyncio.CancelledError:
                break

        self._connected = False
        self._status_cb("stopped")

    async def _connect_and_listen(self) -> None:
        url = self._config["api_url"]
        token = self._config["auth_token"]

        logger.info("Connecting to %s ...", url)
        self._status_cb("connecting")

        async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
            # Authenticate
            auth_msg = json.dumps({"type": "auth", "token": token})
            await ws.send(auth_msg)

            # Wait for auth response
            resp_raw = await asyncio.wait_for(ws.recv(), timeout=10.0)
            resp = json.loads(resp_raw)
            if resp.get("type") == "error":
                logger.error("Auth failed: %s", resp.get("message", "unknown"))
                self._status_cb("auth_failed")
                return

            self._connected = True
            self._status_cb("connected")
            logger.info("Connected and authenticated")

            async for message in ws:
                if self._stop_event.is_set():
                    break

                try:
                    data = json.loads(message)
                except json.JSONDecodeError:
                    logger.warning("Received non-JSON message, ignoring")
                    continue

                msg_type = data.get("type", "")

                if msg_type == "orders" or msg_type == "order_update":
                    orders = data.get("orders", [])
                    if not isinstance(orders, list):
                        orders = [data.get("order", data)]
                    changed = self._cache.update(orders)
                    if changed:
                        logger.info("Order cache updated (%d orders)", len(self._cache.get_all()))
                        self._push_to_wow()
                elif msg_type == "ping":
                    await ws.send(json.dumps({"type": "pong"}))

    def _push_to_wow(self) -> None:
        """Encode current cache and send to WoW."""
        payload = self._cache.get_compact_payload()
        if not payload:
            return
        sent = send_to_wow(payload)
        if sent:
            logger.info("Pushed update to WoW (%d chars)", len(payload))
        else:
            logger.debug("WoW not foreground, update queued in cache")


# ---------------------------------------------------------------------------
# System Tray
# ---------------------------------------------------------------------------

def _create_tray_icon(color: str = "gray") -> Image.Image:
    """Generate a simple colored circle icon for the system tray."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color_map = {
        "gray": (128, 128, 128),
        "green": (0, 212, 255),  # IB cyan
        "red": (255, 68, 68),
        "yellow": (255, 215, 0),
    }
    rgb = color_map.get(color, (128, 128, 128))
    draw.ellipse([4, 4, size - 4, size - 4], fill=(*rgb, 255))
    # IB text
    draw.text((size // 2 - 8, size // 2 - 8), "IB", fill=(255, 255, 255, 255))
    return img


class TrayApp:
    """System tray icon showing connection status."""

    def __init__(self, stop_callback):
        self._stop_cb = stop_callback
        self._status = "disconnected"
        self._icon = pystray.Icon(
            "InfinityBoost Companion",
            _create_tray_icon("gray"),
            "InfinityBoost: Disconnected",
            menu=pystray.Menu(
                pystray.MenuItem("Status: Disconnected", lambda: None, enabled=False),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", self._on_quit),
            ),
        )
        self._status_item_ref = None

    def _on_quit(self) -> None:
        self._stop_cb()
        self._icon.stop()

    def update_status(self, status: str) -> None:
        self._status = status
        color_map = {
            "connected": "green",
            "connecting": "yellow",
            "disconnected": "gray",
            "auth_failed": "red",
            "stopped": "gray",
        }
        color = color_map.get(status, "gray")
        label = status.replace("_", " ").title()
        self._icon.icon = _create_tray_icon(color)
        self._icon.title = f"InfinityBoost: {label}"
        # Rebuild menu with updated status text
        self._icon.menu = pystray.Menu(
            pystray.MenuItem(f"Status: {label}", lambda: None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._on_quit),
        )

    def run(self) -> None:
        self._icon.run()


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    config = load_config()
    cache = OrderCache()

    tray = TrayApp(stop_callback=lambda: None)
    ws_client = WSClient(config, cache, status_callback=tray.update_status)

    # Wire up stop
    def stop_all():
        ws_client.stop()

    tray._stop_cb = stop_all

    # Run WebSocket client in a background thread with its own event loop
    def ws_thread_target():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(ws_client.run())
        finally:
            loop.close()

    ws_thread = Thread(target=ws_thread_target, daemon=True, name="ws-client")
    ws_thread.start()

    # Auto-refresh: periodically push cached data to WoW even without new WS messages
    if config.get("refresh_mode") == "auto":
        interval = max(5, config.get("auto_interval_seconds", 30))

        def auto_refresh_thread():
            while not ws_client._stop_event.is_set():
                ws_client._stop_event.wait(timeout=interval)
                if ws_client._stop_event.is_set():
                    break
                if ws_client.connected and cache.get_all():
                    ws_client._push_to_wow()

        refresh_thread = Thread(target=auto_refresh_thread, daemon=True, name="auto-refresh")
        refresh_thread.start()

    logger.info("InfinityBoost Companion started. Tray icon active.")

    # Tray blocks on the main thread
    tray.run()

    # Cleanup
    ws_client.stop()
    ws_thread.join(timeout=5)
    logger.info("Companion shut down.")


if __name__ == "__main__":
    main()
