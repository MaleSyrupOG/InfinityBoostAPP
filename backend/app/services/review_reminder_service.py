"""Service for review reminder query logic used by the background task."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.audit import AuditLog, AuditAction
from app.models.customer import Review
from app.models.order import Order, OrderStatus
from app.models.raid import RaidSeat
from app.models.user import User


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def get_orders_needing_reminder(
    db: AsyncSession, delay_hours: int = 1
) -> List[Order]:
    """Return completed orders past the delay, within 7 days, with no review
    and no REVIEW_REMINDER_SENT audit log in the last 24h.

    Orders are returned with ``customer`` and ``service`` relationships
    eagerly loaded via ``selectinload``.
    """
    cutoff = _utc_now_naive() - timedelta(hours=delay_hours)
    max_age = _utc_now_naive() - timedelta(days=7)

    result = await db.execute(
        select(Order)
        .options(selectinload(Order.customer), selectinload(Order.service))
        .outerjoin(Review, Review.order_id == Order.id)
        .where(
            Order.status == OrderStatus.COMPLETED,
            Order.completed_at < cutoff,
            Order.completed_at > max_age,
            Review.id.is_(None),
            Order.customer.has(User.deleted_at.is_(None)),
            ~exists().where(RaidSeat.order_id == Order.id, RaidSeat.is_absent),  # they did not come, so they have nothing to say of it
        )
    )
    orders = result.scalars().all()

    qualifying: List[Order] = []
    dedup_cutoff = _utc_now_naive() - timedelta(hours=24)
    for order in orders:
        existing = await db.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.REVIEW_REMINDER_SENT,
                AuditLog.resource_id == str(order.id),
                AuditLog.created_at > dedup_cutoff,
            )
        )
        if existing.scalars().first():
            continue
        qualifying.append(order)
    return qualifying
