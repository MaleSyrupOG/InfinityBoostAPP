"""Post-commit updates for the same team in Discord and the web dashboard."""
import logging

import httpx
from sqlalchemy import select

from app.config import get_settings
from app.models.order import OrderBooster
from app.models.user import User
from app.websocket import manager

logger = logging.getLogger(__name__)


async def refresh_team(db, order, *extra_ids, invitation_only=False):
    """No personal details on the socket. Each view reads its own authorized projection."""
    if order.required_boosters <= 1:
        return
    ids = select(OrderBooster.booster_id).where(OrderBooster.order_id == order.id)
    accounts = await db.scalars(select(User.discord_id).where(
        User.id.in_(ids) | User.id.in_([order.customer_id, order.booster_id, *extra_ids])
    ))
    for discord_id in accounts:
        if discord_id:
            try:
                await manager.send_personal({
                    "type": "team_update",
                    "data": {"order_id": str(order.id), "invitation_only": invitation_only},
                }, discord_id)
            except Exception:
                logger.warning("Team session offline for %s", order.order_number)


async def notify_team(number: str, action: str, **fields):
    settings = get_settings()
    if not settings.bot_webhook_url:
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{settings.bot_webhook_url}/webhook/team-update",
                headers={"X-Bot-Key": settings.bot_api_key},
                json={"order_number": number, "action": action, **fields},
            )
            response.raise_for_status()
    except httpx.HTTPError:
        logger.warning("Discord team update unavailable for %s (%s)", number, action)
