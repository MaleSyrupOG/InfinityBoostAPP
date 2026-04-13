"""Shared helpers for admin sub-modules."""

import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url


async def notify_bot_payment_confirmed(
    customer_discord_id: str,
    order_number: str,
    gold_amount: int,
    service_name: str | None,
) -> None:
    """Fire-and-forget: notify bot that admin confirmed a payment."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-payment-confirmed",
                json={
                    "customer_discord_id": customer_discord_id,
                    "order_number": order_number,
                    "gold_amount": gold_amount,
                    "service_name": service_name,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of payment confirmation for %s: %s", order_number, e)


async def notify_bot_payment_rejected(
    customer_discord_id: str,
    order_number: str,
    rejection_reason: str,
    gold_amount: int,
) -> None:
    """Fire-and-forget: notify bot that admin rejected a payment."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-payment-rejected",
                json={
                    "customer_discord_id": customer_discord_id,
                    "order_number": order_number,
                    "rejection_reason": rejection_reason,
                    "gold_amount": gold_amount,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of payment rejection for %s: %s", order_number, e)
