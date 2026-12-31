"""
InfinityBoost Companion App
Bridges the web API order feed to the WoW addon through the clipboard.

Features:
- Discord OAuth login (opens browser, captures callback on localhost:9847)
- WebSocket connection to wss://api.infinityboost.me/ws/orders
- Order caching and Base64-encoded updates to WoW, to paste with /ib quickimport
- System tray icon with connection status
- Auto-reconnect with exponential backoff
"""

import asyncio
import base64
import html
import json
import logging
import sys
import time
import webbrowser
from functools import partial
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from threading import Thread, Event
from urllib.parse import urlparse, parse_qs

import requests
import websockets
import yaml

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

API_BASE = "https://api.infinityboost.me"
WS_URL = "wss://api.infinityboost.me/ws/orders"
DISCORD_CLIENT_ID = "1448437657821511780"
COMPANION_REDIRECT_URI = "http://localhost:9847/callback"
OAUTH_PORT = 9847
SIGN_IN_SECONDS = 300  # with a password and a code of the phone. After that the companion closes, or Re-login in the tray asks again

DEFAULT_CONFIG = {
    "api_url": WS_URL,
    "auth_token": "",
    "refresh_mode": "auto",
    "auto_interval_seconds": 30,
}

CONFIG_PATH = Path(__file__).parent / "config.yaml"


def load_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh) or {}
    else:
        cfg = {}
    return {**DEFAULT_CONFIG, **cfg}


def save_config(config: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        yaml.dump(config, fh, default_flow_style=False)


# ---------------------------------------------------------------------------
# Discord OAuth Login
# ---------------------------------------------------------------------------

class OAuthCallbackHandler(BaseHTTPRequestHandler):
    """HTTP handler that captures the Discord OAuth callback."""

    timeout = 10  # whoever opens the address and says nothing does not stop the wait
    state: str | None = None  # of the sign-in that is waited for
    auth_code: str | None = None

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return

        params = parse_qs(parsed.query)
        code = params.get("code", [None])[0]
        is_ours = params.get("state", [None])[0] == OAuthCallbackHandler.state

        if code and is_ours:
            OAuthCallbackHandler.auth_code = code
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"""
            <html><body style="background:#080812;color:#00d4ff;font-family:sans-serif;
            display:flex;align-items:center;justify-content:center;height:100vh;margin:0">
            <div style="text-align:center">
            <h1>&#x2705; Login Successful</h1>
            <p style="color:#a5b4fc">You can close this window and return to the companion app.</p>
            </div></body></html>
            """)
        else:
            error = params.get("error_description", params.get("error", ["Unknown error"]))[0] if is_ours else (
                "This is not the answer of this sign-in. Use the page that the companion opened.")
            self.send_response(400)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f"""
            <html><body style="background:#080812;color:#ff4444;font-family:sans-serif;
            display:flex;align-items:center;justify-content:center;height:100vh;margin:0">
            <div style="text-align:center">
            <h1>&#x274C; Login Failed</h1>
            <p style="color:#a5b4fc">{html.escape(error)}</p>
            </div></body></html>
            """.encode())

    def log_message(self, format, *args):
        pass  # Suppress HTTP server logs


def discord_login() -> str | None:
    """Run Discord OAuth flow: open browser, capture callback, exchange for JWT.
    Returns the JWT access token or None on failure."""

    # Step 1: Get OAuth state from backend
    logger.info("Starting Discord login...")
    try:
        state_resp = requests.post(f"{API_BASE}/auth/oauth-state", timeout=10)
        state_resp.raise_for_status()
        state = state_resp.json()["state"]
    except Exception as exc:
        logger.error("Failed to get OAuth state: %s", exc)
        return None

    # Step 2: Start local callback server
    OAuthCallbackHandler.auth_code, OAuthCallbackHandler.state = None, state
    server = HTTPServer(("127.0.0.1", OAUTH_PORT), OAuthCallbackHandler)

    # Step 3: Open Discord authorize URL in browser
    authorize_url = (
        f"https://discord.com/api/oauth2/authorize"
        f"?client_id={DISCORD_CLIENT_ID}"
        f"&redirect_uri={COMPANION_REDIRECT_URI}"
        f"&response_type=code"
        f"&scope=identify"
        f"&state={state}"
    )
    logger.info("Opening browser for Discord login...")
    webbrowser.open(authorize_url)

    # Step 4: Wait for callback
    logger.info("Waiting for Discord callback on localhost:%d ...", OAUTH_PORT)
    until = time.monotonic() + SIGN_IN_SECONDS
    while OAuthCallbackHandler.auth_code is None and (left := until - time.monotonic()) > 0:
        server.timeout = left
        server.handle_request()

    server.server_close()
    code = OAuthCallbackHandler.auth_code

    if not code:
        logger.error("No auth code received from Discord")
        return None

    # Step 5: Exchange code for JWT via backend
    logger.info("Exchanging auth code for token...")
    try:
        token_resp = requests.post(
            f"{API_BASE}/auth/discord",
            params={
                "code": code,
                "redirect_uri": COMPANION_REDIRECT_URI,
                "state": state,
            },
            timeout=15,
        )
        token_resp.raise_for_status()
        data = token_resp.json()
        access_token = data.get("access_token")
        refresh_token = data.get("refresh_token")
        user = data.get("user", {})
        username = user.get("discord_username", user.get("username", "Unknown"))
        logger.info("Logged in as: %s", username)
        return access_token, refresh_token
    except Exception as exc:
        logger.error("Token exchange failed: %s", exc)
        return None


def refresh_access_token(refresh_token: str) -> tuple[str, str] | None:
    """Use a refresh token to get a new access token. Returns (access, refresh) or None."""
    try:
        resp = requests.post(
            f"{API_BASE}/auth/refresh",
            json={"refresh_token": refresh_token},
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data.get("access_token"), data.get("refresh_token")
    except Exception as exc:
        logger.warning("Token refresh failed: %s", exc)
    return None


def ensure_auth(config: dict) -> dict:
    """Ensure config has a valid auth token. Tries refresh, then Discord login."""
    token = config.get("auth_token", "")

    if token:
        # Verify token is still valid
        try:
            resp = requests.get(
                f"{API_BASE}/auth/me",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
            if resp.status_code == 200:
                user = resp.json()
                logger.info("Authenticated as: %s", user.get("discord_username", "Unknown"))
                return config
        except Exception:
            pass

        # Access token expired — try refresh
        rt = config.get("refresh_token", "")
        if rt:
            logger.info("Access token expired, refreshing...")
            result = refresh_access_token(rt)
            if result:
                config["auth_token"] = result[0]
                config["refresh_token"] = result[1]
                save_config(config)
                logger.info("Token refreshed successfully")
                return config
            else:
                logger.warning("Refresh failed, need re-login")

    # Token missing or refresh failed — run Discord login
    result = discord_login()
    if not result:
        logger.error("Login failed. Cannot continue without authentication.")
        sys.exit(1)

    access_token, refresh_token = result
    config["auth_token"] = access_token
    config["refresh_token"] = refresh_token or ""
    save_config(config)
    logger.info("Tokens saved to config.yaml")
    return config


# ---------------------------------------------------------------------------
# Clipboard bridge to WoW
# ---------------------------------------------------------------------------


def send_to_wow(payload_b64: str, tray: "TrayApp | None" = None) -> bool:
    """Copy order data to clipboard for pasting into WoW's Quick Import bar.

    The addon's /ib quickimport provides a paste bar that auto-detects
    [IBLive:1] format. User pastes with Ctrl+V in WoW.
    """
    import subprocess

    live_string = f"[IBLive:1]{payload_b64}"

    # Copy to Windows clipboard via clip.exe (works even when WoW isn't foreground)
    try:
        process = subprocess.Popen(["clip.exe"], stdin=subprocess.PIPE)
        process.communicate(live_string.encode("utf-16-le"))
        logger.info("Order data copied to clipboard (%d chars) — paste in WoW with /ib quickimport", len(live_string))
        if tray:
            tray.notify("Order update copied to clipboard — paste in WoW")
        return True
    except Exception as e:
        logger.error("Failed to copy to clipboard: %s", e)
        return False


# ---------------------------------------------------------------------------
# Order cache
# ---------------------------------------------------------------------------

class OrderCache:
    def __init__(self):
        self._orders: dict[str, dict] = {}
        self._last_update: float = 0.0

    @property
    def last_update(self) -> float:
        return self._last_update

    def update(self, orders: list[dict]) -> bool:
        changed = False
        new_ids = set()
        for order in orders:
            oid = str(order.get("id", order.get("order_number", "")))
            new_ids.add(oid)
            existing = self._orders.get(oid)
            if existing != order:
                self._orders[oid] = order
                changed = True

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
        compact = []
        for order in self._orders.values():
            # Map from API field names to addon's compact field names
            svc = order.get("service_name", "")
            if not svc and order.get("service"):
                svc = order["service"].get("name", "") if isinstance(order["service"], dict) else str(order["service"])

            # Use character name + realm (WoW identity), not Discord username
            char_name = order.get("character_name", "")
            char_realm = order.get("character_realm", "")
            cust = f"{char_name}-{char_realm}" if char_name and char_realm else char_name or ""

            compact.append({
                "id": order.get("id") or order.get("order_number"),
                "num": order.get("order_number", ""),
                "svc": svc,
                "cust": cust,
                "st": order.get("status", ""),
                "gold": order.get("total_gold", order.get("gold_paid", 0)),
                "region": order.get("region", ""),
            })
        # The names go as they are, as in bot/addon_codes.py: the addon does not read the codes of JSON for a letter with an accent
        raw = json.dumps(compact, separators=(",", ":"), ensure_ascii=False)
        return base64.b64encode(raw.encode("utf-8")).decode("ascii")


# ---------------------------------------------------------------------------
# WebSocket client
# ---------------------------------------------------------------------------

class WSClient:
    def __init__(self, config: dict, cache: OrderCache, status_callback, tray=None):
        self._config = config
        self._cache = cache
        self._status_cb = status_callback
        self._tray = tray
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
                backoff = 1.0
            except (
                websockets.exceptions.ConnectionClosed,
                websockets.exceptions.InvalidURI,
                websockets.exceptions.InvalidHandshake,
                OSError,
            ) as exc:
                if self._connected:  # it was taken: the waits of the times before are over
                    backoff = 1.0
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
            auth_msg = json.dumps({"type": "auth", "token": token})
            await ws.send(auth_msg)

            # The server says {"type": "connected"} once auth passed. An older one says nothing.
            # If auth fails, the server closes the connection (caught by ConnectionClosed).
            # Wait briefly to detect immediate rejection.
            try:
                resp_raw = await asyncio.wait_for(ws.recv(), timeout=2.0)
                resp = json.loads(resp_raw)
                if resp.get("type") == "error":
                    logger.error("Auth failed: %s", resp.get("message", "unknown"))
                    self._status_cb("auth_failed")
                    return
                # If we got a valid message, process it below
                logger.info("Got initial message: %s", resp.get("type", "unknown"))
            except asyncio.TimeoutError:
                pass  # No immediate response = auth accepted, connection open

            self._connected = True
            self._status_cb("connected")
            logger.info("Connected and authenticated")

            # Fetch existing orders on connect
            await self._fetch_and_update()

            async for message in ws:
                if self._stop_event.is_set():
                    break

                try:
                    data = json.loads(message)
                except json.JSONDecodeError:
                    continue

                msg_type = data.get("type", "")

                if msg_type in ("order_update", "new_order", "step_update"):
                    # WebSocket messages are sparse — fetch full order list from API
                    order_data = data.get("data", {})
                    order_num = order_data.get("order_number", "?")
                    logger.info("WS event: %s for %s — fetching full order list", msg_type, order_num)
                    await self._fetch_and_update()
                elif msg_type == "ping":
                    await ws.send(json.dumps({"type": "pong"}))

    async def _fetch_and_update(self) -> None:
        """Fetch full order list from REST API and update cache."""
        token = self._config.get("auth_token", "")
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                api_base = self._config.get("api_url", "").replace("wss://", "https://").replace("ws://", "http://").replace("/ws/orders", "")
                async with session.get(
                    f"{api_base}/orders",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"page_size": 50},
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        orders = data.get("orders", data) if isinstance(data, dict) else data
                        if isinstance(orders, list):
                            # Filter out cancelled and completed orders
                            active = [o for o in orders if o.get("status", "").lower() not in ("cancelled", "completed")]
                            changed = self._cache.update(active)
                            if changed:
                                logger.info("Fetched %d active orders from API (%d total)", len(active), len(orders))
                                self._push_to_wow()
                    else:
                        logger.warning("Failed to fetch orders: HTTP %d", resp.status)
        except ImportError:
            # aiohttp not installed — fall back to sparse WS data
            logger.warning("aiohttp not installed — using sparse WebSocket data")
        except Exception as e:
            logger.warning("Failed to fetch orders: %s", e)

    def _push_to_wow(self) -> None:
        payload = self._cache.get_compact_payload()
        if not payload:
            return
        send_to_wow(payload, self._tray)


# ---------------------------------------------------------------------------
# System Tray
# ---------------------------------------------------------------------------

def _create_tray_icon(color: str = "gray"):
    from PIL import Image, ImageDraw

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color_map = {
        "gray": (128, 128, 128),
        "green": (0, 212, 255),
        "red": (255, 68, 68),
        "yellow": (255, 215, 0),
    }
    rgb = color_map.get(color, (128, 128, 128))
    draw.ellipse([4, 4, size - 4, size - 4], fill=(*rgb, 255))
    draw.text((size // 2 - 8, size // 2 - 8), "IB", fill=(255, 255, 255, 255))
    return img


class TrayApp:
    def __init__(self, stop_callback, relogin_callback):
        self._stop_cb = stop_callback
        self._relogin_cb = relogin_callback
        self._status = "disconnected"
        import pystray
        self._icon = pystray.Icon(
            "InfinityBoost Companion",
            _create_tray_icon("gray"),
            "InfinityBoost: Disconnected",
            menu=self._build_menu("Disconnected"),
        )

    def _build_menu(self, label: str):
        import pystray
        return pystray.Menu(
            pystray.MenuItem(f"Status: {label}", lambda: None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Re-login", self._on_relogin),
            pystray.MenuItem("Quit", self._on_quit),
        )

    def _on_quit(self) -> None:
        self._stop_cb()
        self._icon.stop()

    def _on_relogin(self) -> None:
        self._relogin_cb()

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
        self._icon.menu = self._build_menu(label)

    def notify(self, message: str) -> None:
        """Show a system tray notification balloon."""
        try:
            self._icon.notify(message, "InfinityBoost")
        except Exception:
            pass  # Some platforms don't support notifications

    def run(self) -> None:
        self._icon.run()


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    config = load_config()

    # Login flow — validates token or opens Discord OAuth
    config = ensure_auth(config)

    cache = OrderCache()

    def do_relogin():
        logger.info("Re-login requested from tray menu")
        config["auth_token"] = ""
        config["refresh_token"] = ""
        save_config(config)
        result = discord_login()
        if result:
            config["auth_token"] = result[0]
            config["refresh_token"] = result[1] or ""
            save_config(config)
            logger.info("Re-login successful, tokens updated")

    tray = TrayApp(stop_callback=lambda: None, relogin_callback=do_relogin)
    ws_client = WSClient(config, cache, status_callback=tray.update_status, tray=tray)

    def stop_all():
        ws_client.stop()

    tray._stop_cb = stop_all

    def ws_thread_target():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(ws_client.run())
        finally:
            loop.close()

    ws_thread = Thread(target=ws_thread_target, daemon=True, name="ws-client")
    ws_thread.start()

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
    tray.run()

    ws_client.stop()
    ws_thread.join(timeout=5)
    logger.info("Companion shut down.")


if __name__ == "__main__":
    main()
