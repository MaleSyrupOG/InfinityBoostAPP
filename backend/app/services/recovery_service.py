"""Startup recovery scan service.

Identifies orders in transitional states that may need admin attention
after a crash or deploy. Flags only — never auto-transitions.
"""

import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction, AuditLog
from app.models.order import Order, OrderStatus, _utc_now_naive
from app.services.audit_service import log_audit_event
from app.services.stuck_order_service import NO_NEWS, NOBODY_HAS_IT, NOT_STARTED, last_news

logger = logging.getLogger("app")


async def scan_transitional_orders(db: AsyncSession) -> list[dict]:
    """Scan for orders in inconsistent or stale transitional states.

    Returns a list of dicts describing each flagged order.
    Creates AuditLog entries with ORDER_RECOVERY_FLAGGED action.
    NEVER modifies order status.
    """
    now = _utc_now_naive()
    flagged: list[dict] = []

    # 1. Expired rolls: ROLLING with roll_ends_at in the past
    expired_rolls = await db.execute(
        select(Order).where(
            Order.takes_a_booster,
            Order.status == OrderStatus.ROLLING,
            Order.roll_ends_at.isnot(None),
            Order.roll_ends_at < now,
        )
    )
    for order in expired_rolls.scalars().all():
        flagged.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "reason": NOBODY_HAS_IT,
            "last_update": (order.roll_ends_at or order.updated_at).isoformat(),
        })

    # 2. Stale assigned: CONFIRMED with booster but no activity for 24 hours
    stale_assigned_threshold = now - timedelta(hours=24)
    stale_assigned = await db.execute(
        select(Order).where(
            Order.takes_a_booster,
            Order.status == OrderStatus.CONFIRMED,
            Order.booster_id.isnot(None),
            Order.updated_at < stale_assigned_threshold,
        )
    )
    for order in stale_assigned.scalars().all():
        flagged.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "reason": NOT_STARTED,
            "last_update": order.updated_at.isoformat(),
        })

    # 3. Stale progress: IN_PROGRESS with no news for 24 hours
    # Also catch orders where step_updated_at is NULL (no step ever recorded)
    stale_progress_threshold = now - timedelta(hours=24)
    moved = func.coalesce(Order.step_updated_at, Order.updated_at)
    news = last_news(moved)
    stale_progress = await db.execute(
        select(Order, news).where(
            Order.takes_a_booster,
            Order.status == OrderStatus.IN_PROGRESS,
            moved < stale_progress_threshold,  # its updates and its pictures are only read then
            news < stale_progress_threshold,
        )
    )
    for order, said_at in stale_progress.all():
        flagged.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "reason": NO_NEWS,
            "last_update": said_at.isoformat(),
        })

    # 4. Very old active orders: any non-terminal order with no change and no news for 72+ hours
    very_old_threshold = now - timedelta(hours=72)
    terminal_statuses = [OrderStatus.COMPLETED, OrderStatus.CANCELLED]
    very_old = await db.execute(
        select(Order).where(
            Order.takes_a_booster,
            Order.status.notin_(terminal_statuses),
            Order.updated_at < very_old_threshold,
            last_news(Order.updated_at) < very_old_threshold,
        )
    )
    existing_ids = {f["order_id"] for f in flagged}
    for order in very_old.scalars().all():
        if str(order.id) not in existing_ids:
            flagged.append({
                "order_id": str(order.id),
                "order_number": order.order_number,
                "status": order.status.value,
                "reason": "Nothing in it has changed for three days",
                "last_update": order.updated_at.isoformat(),
            })

    if not flagged:
        logger.info("[RECOVERY] No transitional orders found")
        return []

    # Deduplicate: skip orders already flagged within the last hour (handles rapid restarts)
    dedup_cutoff = now - timedelta(hours=1)
    order_ids = [f["order_id"] for f in flagged]
    existing_flags = await db.execute(
        select(AuditLog.resource_id)
        .where(
            AuditLog.action == AuditAction.ORDER_RECOVERY_FLAGGED,
            AuditLog.resource_id.in_(order_ids),
            AuditLog.created_at > dedup_cutoff,
        )
    )
    already_flagged = {row[0] for row in existing_flags.all()}

    new_flagged: list[dict] = []
    for info in flagged:
        if info["order_id"] in already_flagged:
            continue
        await log_audit_event(
            db,
            action=AuditAction.ORDER_RECOVERY_FLAGGED,
            resource_type="order",
            resource_id=info["order_id"],
            resource_name=info["order_number"],
            details={
                "status": info["status"],
                "reason": info["reason"],
                "last_update": info["last_update"],
            },
        )
        new_flagged.append(info)

    if new_flagged:
        await db.commit()
        logger.warning("[RECOVERY] Flagged %d orders for admin review", len(new_flagged))
    else:
        logger.info("[RECOVERY] All flagged orders already reported within the last hour")

    return new_flagged
