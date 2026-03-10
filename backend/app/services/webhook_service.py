"""Webhook service for external integrations."""

import logging
import hmac
import hashlib
import json
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
import httpx

logger = logging.getLogger(__name__)

from app.models.audit import (
    Webhook, WebhookEventType, WebhookDelivery, WebhookDeliveryStatus
)


async def create_webhook(
    db: AsyncSession,
    name: str,
    url: str,
    events: list[str],
    secret: Optional[str] = None,
    description: Optional[str] = None,
    created_by: Optional[str] = None
) -> Webhook:
    """Create a new webhook configuration."""
    webhook = Webhook(
        name=name,
        url=url,
        events=events,
        secret=secret,
        description=description,
        created_by=created_by
    )
    db.add(webhook)
    await db.commit()
    await db.refresh(webhook)
    return webhook


async def update_webhook(
    db: AsyncSession,
    webhook_id: str,
    **kwargs
) -> Optional[Webhook]:
    """Update a webhook configuration."""
    result = await db.execute(select(Webhook).where(Webhook.id == webhook_id))
    webhook = result.scalar_one_or_none()

    if not webhook:
        return None

    _WEBHOOK_ALLOWED_FIELDS = {"name", "url", "events", "secret", "description", "is_active"}
    for key, value in kwargs.items():
        if key in _WEBHOOK_ALLOWED_FIELDS:
            setattr(webhook, key, value)

    webhook.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()
    await db.refresh(webhook)
    return webhook


async def delete_webhook(db: AsyncSession, webhook_id: str) -> bool:
    """Delete a webhook and its delivery logs."""
    result = await db.execute(select(Webhook).where(Webhook.id == webhook_id))
    webhook = result.scalar_one_or_none()

    if not webhook:
        return False

    await db.delete(webhook)
    await db.commit()
    return True


async def get_webhooks(
    db: AsyncSession,
    active_only: bool = False
) -> list[Webhook]:
    """Get all webhooks."""
    query = select(Webhook)
    if active_only:
        query = query.where(Webhook.is_active == True)
    query = query.order_by(Webhook.created_at.desc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def get_webhook_by_id(db: AsyncSession, webhook_id: str) -> Optional[Webhook]:
    """Get a webhook by ID."""
    result = await db.execute(select(Webhook).where(Webhook.id == webhook_id))
    return result.scalar_one_or_none()


def generate_signature(payload: dict, secret: str) -> str:
    """Generate HMAC-SHA256 signature for webhook payload."""
    payload_json = json.dumps(payload, separators=(',', ':'), sort_keys=True)
    signature = hmac.new(
        secret.encode('utf-8'),
        payload_json.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    return f"sha256={signature}"


async def trigger_webhooks(
    db: AsyncSession,
    event_type: WebhookEventType,
    payload: dict
) -> list[WebhookDelivery]:
    """
    Trigger all webhooks subscribed to an event type.

    Args:
        db: Database session
        event_type: The event type to trigger
        payload: The event payload data

    Returns:
        List of delivery records
    """
    # Get all active webhooks subscribed to this event
    result = await db.execute(
        select(Webhook).where(
            Webhook.is_active == True
        )
    )
    webhooks = result.scalars().all()

    deliveries = []
    for webhook in webhooks:
        # Check if webhook is subscribed to this event
        if event_type.value not in (webhook.events or []):
            continue

        # Create delivery record
        delivery = WebhookDelivery(
            webhook_id=webhook.id,
            event_type=event_type.value,
            payload=payload,
            status=WebhookDeliveryStatus.PENDING
        )
        db.add(delivery)
        await db.commit()
        await db.refresh(delivery)

        # Attempt delivery asynchronously
        asyncio.create_task(
            deliver_webhook(db, delivery, webhook)
        )

        deliveries.append(delivery)

    return deliveries


async def deliver_webhook(
    db: AsyncSession,
    delivery: WebhookDelivery,
    webhook: Webhook,
    max_retries: int = 3
) -> bool:
    """
    Attempt to deliver a webhook.

    Returns True if successful, False otherwise.
    """
    # Build full payload with metadata
    full_payload = {
        "event": delivery.event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": delivery.payload
    }

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "InfinityBoost-Webhook/1.0",
        "X-Webhook-Event": delivery.event_type,
        "X-Webhook-Delivery": str(delivery.id)
    }

    # Add signature if secret is configured
    if webhook.secret:
        headers["X-Webhook-Signature"] = generate_signature(full_payload, webhook.secret)

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                webhook.url,
                json=full_payload,
                headers=headers,
                timeout=30.0
            )

            # Update delivery record
            delivery.attempt_count += 1
            delivery.response_status = response.status_code
            delivery.response_body = response.text[:1000] if response.text else None

            if 200 <= response.status_code < 300:
                delivery.status = WebhookDeliveryStatus.SUCCESS
                delivery.delivered_at = datetime.now(timezone.utc).replace(tzinfo=None)

                # Update webhook success tracking
                webhook.last_triggered_at = datetime.now(timezone.utc).replace(tzinfo=None)
                webhook.last_success_at = datetime.now(timezone.utc).replace(tzinfo=None)
                webhook.failure_count = 0

                await db.commit()
                return True
            else:
                raise Exception(f"HTTP {response.status_code}")

    except Exception as e:  # Intentionally broad: catches HTTP errors, timeouts, DNS, and non-2xx re-raises for retry logic
        logger.warning("Webhook delivery %s to %s failed (attempt %d): %s", delivery.id, webhook.url, delivery.attempt_count + 1, e)
        # Update delivery record with failure
        delivery.attempt_count += 1
        delivery.error_message = str(e)[:500]

        # Check if we should retry
        if delivery.attempt_count < max_retries:
            delivery.status = WebhookDeliveryStatus.RETRYING
            # Exponential backoff: 1min, 5min, 15min
            retry_delay = (delivery.attempt_count ** 2) * 60
            delivery.next_retry_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=retry_delay)

            # Schedule retry
            asyncio.create_task(
                retry_webhook_after_delay(db, str(delivery.id), retry_delay)
            )
        else:
            delivery.status = WebhookDeliveryStatus.FAILED

            # Update webhook failure tracking
            webhook.last_triggered_at = datetime.now(timezone.utc).replace(tzinfo=None)
            webhook.last_failure_at = datetime.now(timezone.utc).replace(tzinfo=None)
            webhook.failure_count += 1

        await db.commit()
        return False


async def retry_webhook_after_delay(db: AsyncSession, delivery_id: str, delay_seconds: int):
    """Wait and retry a webhook delivery."""
    await asyncio.sleep(delay_seconds)

    # Refetch delivery and webhook from database
    from app.database import async_session

    async with async_session() as new_db:
        result = await new_db.execute(
            select(WebhookDelivery).where(WebhookDelivery.id == delivery_id)
        )
        delivery = result.scalar_one_or_none()

        if not delivery or delivery.status != WebhookDeliveryStatus.RETRYING:
            return

        webhook_result = await new_db.execute(
            select(Webhook).where(Webhook.id == delivery.webhook_id)
        )
        webhook = webhook_result.scalar_one_or_none()

        if webhook and webhook.is_active:
            await deliver_webhook(new_db, delivery, webhook)


async def get_webhook_deliveries(
    db: AsyncSession,
    webhook_id: Optional[str] = None,
    status: Optional[WebhookDeliveryStatus] = None,
    limit: int = 50,
    offset: int = 0
) -> tuple[list[WebhookDelivery], int]:
    """Get webhook delivery logs with filtering."""
    from sqlalchemy import func

    query = select(WebhookDelivery)
    count_query = select(func.count(WebhookDelivery.id))

    if webhook_id:
        query = query.where(WebhookDelivery.webhook_id == webhook_id)
        count_query = count_query.where(WebhookDelivery.webhook_id == webhook_id)

    if status:
        query = query.where(WebhookDelivery.status == status)
        count_query = count_query.where(WebhookDelivery.status == status)

    total_result = await db.execute(count_query)
    total = total_result.scalar()

    query = query.order_by(WebhookDelivery.created_at.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    deliveries = result.scalars().all()

    return list(deliveries), total


# Convenience functions to trigger specific events
async def trigger_order_event(
    db: AsyncSession,
    event_type: WebhookEventType,
    order,
    extra_data: Optional[dict] = None
):
    """Trigger webhook for an order event."""
    payload = {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": order.status.value,
        "total_gold": order.total_gold,
        "gold_paid": order.gold_paid,
        "customer_id": str(order.customer_id) if order.customer_id else None,
        "booster_id": str(order.booster_id) if order.booster_id else None,
        "service_name": order.service_name,
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }
    if extra_data:
        payload.update(extra_data)

    return await trigger_webhooks(db, event_type, payload)


async def trigger_payment_event(
    db: AsyncSession,
    event_type: WebhookEventType,
    transaction,
    order
):
    """Trigger webhook for a payment event."""
    payload = {
        "transaction_id": str(transaction.id),
        "order_id": str(order.id),
        "order_number": order.order_number,
        "type": transaction.type.value,
        "gold_amount": transaction.gold_amount,
        "total_gold": order.total_gold,
        "gold_paid": order.gold_paid,
        "created_at": transaction.created_at.isoformat() if transaction.created_at else None,
    }
    return await trigger_webhooks(db, event_type, payload)


async def trigger_dispute_event(
    db: AsyncSession,
    event_type: WebhookEventType,
    dispute,
    order=None
):
    """Trigger webhook for a dispute event."""
    payload = {
        "dispute_id": str(dispute.id),
        "order_id": str(dispute.order_id),
        "status": dispute.status.value,
        "category": dispute.category.value if dispute.category else None,
        "priority": dispute.priority,
        "created_at": dispute.created_at.isoformat() if dispute.created_at else None,
    }
    if order:
        payload["order_number"] = order.order_number

    return await trigger_webhooks(db, event_type, payload)
