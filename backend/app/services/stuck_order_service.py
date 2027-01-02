"""Stuck order detection service.

Identifies orders that haven't progressed within expected timeframes:
- CONFIRMED with booster assigned for 2x max_start_time
- IN_PROGRESS with no news for 2x max_completion_time: its stage moves, or somebody posts an update or a picture of it
- ROLLING with expired roll_ends_at
"""

import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.audit import AuditAction, AuditLog
from app.models.customer import OrderProgress
from app.models.customer_experience import OrderScreenshot
from app.models.order import Order, OrderStatus, _utc_now_naive
from app.services.audit_service import log_audit_event

logger = logging.getLogger("app")

# Default stuck thresholds (minutes) — used when no SLA config exists
DEFAULT_MAX_START_TIME = 120
DEFAULT_MAX_COMPLETION_TIME = 180

# Stuck threshold multiplier (2x SLA = stuck)
STUCK_MULTIPLIER = 2

# Why an order that does not move is one for an admin. The alert of Discord and the Audit Log say it with these words
NOT_STARTED = "Its booster has not started it"
NO_NEWS = "Its stage has not changed, and nobody has posted a new update"
NOBODY_HAS_IT = "Its roll is over, and nobody has it"


def last_news(moved):
    """When somebody last said how an order goes: it `moved`, or an update or a picture of it was posted. Column for a query on Order."""
    posted = (select(func.max(what.created_at)).where(what.order_id == Order.id).correlate(Order).scalar_subquery()
              for what in (OrderProgress, OrderScreenshot))
    return func.greatest(moved, *posted)  # of the ones that there are


async def check_stuck_orders(db: AsyncSession) -> list[dict]:
    """Identify orders stuck in transitional states.

    Returns a list of dicts with details for each stuck order.
    Creates AuditLog entries for newly flagged orders (deduplicates
    against existing entries within the last 24 hours).
    """
    now = _utc_now_naive()
    flagged: list[dict] = []

    # 1. CONFIRMED with booster assigned and no activity for 2x max_start_time
    start_threshold = now - timedelta(minutes=DEFAULT_MAX_START_TIME * STUCK_MULTIPLIER)
    confirmed_stuck = await db.execute(
        select(Order)
        .options(selectinload(Order.booster), selectinload(Order.service))
        .where(
            Order.takes_a_booster,
            Order.status == OrderStatus.CONFIRMED,
            Order.booster_id.isnot(None),
            Order.updated_at < start_threshold,
        )
    )
    for order in confirmed_stuck.scalars().all():
        hours_stuck = (now - order.updated_at).total_seconds() / 3600
        flagged.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "booster_discord_id": order.booster.discord_id if order.booster else None,
            "booster_name": order.booster.discord_username if order.booster else None,
            "service_name": order.sold_as(order.service),
            "hours_stuck": round(hours_stuck, 1),
            "last_update": order.updated_at.isoformat(),
            "reason": NOT_STARTED,
        })

    # 2. IN_PROGRESS with no news for 2x max_completion_time
    # Also catch orders where step_updated_at is NULL (no step ever recorded)
    moved = func.coalesce(Order.step_updated_at, Order.updated_at)
    news = last_news(moved)
    completion_threshold = now - timedelta(minutes=DEFAULT_MAX_COMPLETION_TIME * STUCK_MULTIPLIER)
    progress_stuck = await db.execute(
        select(Order, news)
        .options(selectinload(Order.booster), selectinload(Order.service))
        .where(
            Order.takes_a_booster,
            Order.status == OrderStatus.IN_PROGRESS,
            moved < completion_threshold,  # its updates and its pictures are only read then
            news < completion_threshold,
        )
    )
    for order, said_at in progress_stuck.all():
        hours_stuck = (now - said_at).total_seconds() / 3600
        flagged.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "booster_discord_id": order.booster.discord_id if order.booster else None,
            "booster_name": order.booster.discord_username if order.booster else None,
            "service_name": order.sold_as(order.service),
            "hours_stuck": round(hours_stuck, 1),
            "last_update": said_at.isoformat(),
            "reason": NO_NEWS,
        })

    # 3. ROLLING with expired roll_ends_at
    expired_rolls = await db.execute(
        select(Order)
        .options(selectinload(Order.booster), selectinload(Order.service))
        .where(
            Order.takes_a_booster,
            Order.status == OrderStatus.ROLLING,
            Order.roll_ends_at.isnot(None),
            Order.roll_ends_at < now,
        )
    )
    for order in expired_rolls.scalars().all():
        hours_stuck = (now - order.roll_ends_at).total_seconds() / 3600
        flagged.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "booster_discord_id": None,
            "booster_name": None,
            "service_name": order.sold_as(order.service),
            "hours_stuck": round(hours_stuck, 1),
            "last_update": order.roll_ends_at.isoformat(),
            "reason": NOBODY_HAS_IT,
        })

    # Deduplicate: skip orders already flagged within the last 24 hours
    if not flagged:
        return []

    dedup_cutoff = now - timedelta(hours=24)
    order_ids = [f["order_id"] for f in flagged]
    existing_flags = await db.execute(
        select(AuditLog.resource_id)
        .where(
            AuditLog.action == AuditAction.ORDER_FLAGGED_STUCK,
            AuditLog.resource_id.in_(order_ids),
            AuditLog.created_at > dedup_cutoff,
        )
    )
    already_flagged = {row[0] for row in existing_flags.all()}

    new_flagged: list[dict] = []
    for info in flagged:
        if info["order_id"] in already_flagged:
            continue

        # Create audit log entry
        await log_audit_event(
            db,
            action=AuditAction.ORDER_FLAGGED_STUCK,
            resource_type="order",
            resource_id=info["order_id"],
            resource_name=info["order_number"],
            details={
                "status": info["status"],
                "hours_stuck": info["hours_stuck"],
                "last_update": info["last_update"],
                "reason": info["reason"],
            },
        )
        new_flagged.append(info)

    if new_flagged:
        await db.commit()

    return new_flagged
