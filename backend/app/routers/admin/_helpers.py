"""Shared helpers for admin sub-modules."""

import logging
from datetime import datetime

import httpx
from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.audit import AuditAction
from app.models.user import User
from app.services.audit_service import log_audit_event

logger = logging.getLogger(__name__)

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url


def refuse_if_changed(row, read_at: datetime, name: str) -> None:
    """Two admins can have the same settings open. The second one does not save over what they did not read.

    Lock the row before: whoever saves at the same time is seen here.
    """
    if row.updated_at != read_at:
        raise HTTPException(409, f"Somebody changed {name} after you opened it. Load what is saved now, and then change it")


async def save_settings(
    db: AsyncSession, row, values: dict, *, admin: User, request: Request, resource_type: str, name: str, about: dict,
) -> None:
    """Give a row of settings its new values, and write down who changed what. The caller owns the commit."""
    changes = {
        field: {"before": getattr(row, field), "after": value}
        for field, value in values.items() if getattr(row, field) != value
    }
    if not changes:
        return
    for field, change in changes.items():
        setattr(row, field, change["after"])
    await log_audit_event(
        db=db, action=AuditAction.ADMIN_SETTING_CHANGED, user=admin,
        resource_type=resource_type, resource_id=str(row.id), resource_name=name,
        details={**about, "changes": changes}, ip_address=request.client.host if request.client else None,
    )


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
