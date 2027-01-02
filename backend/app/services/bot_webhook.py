"""The one door to the bot. What it refuses, or what it could not do, is in the log and in the answer, and never lost in silence."""
import asyncio
import logging
from typing import Sequence

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def has_bot() -> bool:
    """Without a bot nobody expects a ticket, nor misses it."""
    return bool(get_settings().bot_webhook_url)


async def tell_bot(what: str, body: dict, *, again_after: Sequence[float] = ()) -> dict | None:
    """Send something to a webhook of the bot, after the commit of what it says. Returns what the bot answers.

    None: there is no bot, it is off or it refused. It never raises, because what it tells is saved already. `again_after`
    are the seconds before each new attempt when the bot cannot attend it now. What it understood and refused is not repeated.
    """
    settings = get_settings()
    if not settings.bot_webhook_url:
        return None
    waits, about = list(again_after), body.get("order_number") or body.get("run_number")
    while True:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{settings.bot_webhook_url}/webhook/{what}", json=body,
                    headers={"X-Bot-Key": settings.bot_api_key}, timeout=10.0,
                )
            response.raise_for_status()
        except httpx.HTTPError as e:
            # Not the body: it can have the code of a payout, or what somebody wrote.
            answered = f"answered {e.response.status_code}" if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
            logger.warning("Discord did not take %s of %s: %s", what, about, answered)
            if not waits or isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500:
                return None
            await asyncio.sleep(waits.pop(0))
            continue
        logger.info("Told Discord %s of %s", what, about)
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        if answer.get("delivered") is False:
            logger.warning("Discord did not deliver %s of %s: the log of the bot says why", what, about)
        return answer


# Seconds before the second and the third attempt: enough for a bot that is reconnecting, or that is opening that ticket.
TICKET_RETRIES = (1, 3)


async def tell_ticket(order_number: str, booster_discord_id: str, former_discord_id: str | None = None) -> None:
    """After the commit: an order for one booster is of this one now, and not of whoever had it. Its ticket follows.

    The bot reads how the order is and does the rest: it has one way of doing it, whoever named them. If this is lost, it
    finds it in its check of the orders.
    """
    await tell_bot("assignment-update", {
        "order_number": order_number, "action": "assigned", "booster_discord_id": booster_discord_id,
        "former_discord_id": former_discord_id,
    }, again_after=TICKET_RETRIES)
