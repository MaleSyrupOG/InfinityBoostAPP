"""Load the bot locally and record webhook counts without logging into Discord."""
from collections import Counter, deque
import asyncio
from contextlib import suppress

from aiohttp import web

from config import Config
from main import bot
from webhook_handlers import _verify_api_key
from webhook_server import create_webhook_app

events = Counter()
told = deque(maxlen=1000)  # the last notices, as the backend sent them: bot_check.py gives them to the real handlers


@web.middleware
async def offline_delivery(request, handler):
    if request.path == "/health":
        return await handler(request)
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        raise web.HTTPUnauthorized()
    if request.path == "/local/events":
        return web.json_response({"events": dict(events), "extensions": sorted(bot.extensions), "told": list(told)})
    if request.match_info.http_exception or request.method != "POST":
        return await handler(request)
    payload = await request.json()
    if not isinstance(payload, dict):
        raise web.HTTPBadRequest()
    events[request.path] += 1
    told.append([request.path.removeprefix("/webhook/"), payload])
    print(f"Offline Discord delivery {request.path} ({events[request.path]})")
    return web.json_response({"success": True, "delivery": "simulated"})


async def open_rolls():
    """Open the roll of every paid order without a booster, as the real bot does. The backend closes it."""
    while True:
        try:
            for order in await bot.shared_api.list_orders(status="confirmed"):
                if not order["booster_id"]:
                    if await bot.shared_api.start_roll(order["order_number"], duration_minutes=60):
                        events["roll-opened"] += 1
        except Exception as exc:
            print(f"Waiting for the local API ({type(exc).__name__})")
        await asyncio.sleep(4)


async def lifecycle(app):
    bot.in_discord = True  # as far as the monitoring knows: Discord is simulated here
    async with bot:
        await bot.load_components()
        print(f"Loaded {len(bot.extensions)} extensions, Discord gateway disconnected")
        worker = asyncio.create_task(open_rolls())
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


if __name__ == "__main__":
    if Config.BOT_TOKEN or Config.GUILD_ID or Config.API_URL != "http://backend:8000" or not Config.BOT_API_KEY:
        raise RuntimeError("Refusing non-local bot configuration")
    app = create_webhook_app(offline_delivery)
    app.router.add_get("/local/events", lambda request: web.Response(status=404))
    app.cleanup_ctx.append(lifecycle)
    web.run_app(app, host="0.0.0.0", port=8080, access_log=None)
