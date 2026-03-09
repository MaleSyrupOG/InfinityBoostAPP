"""Tier evaluation and assignment service for advertiser tier system.

All functions use db.flush() only — the caller owns the commit.
"""

from datetime import datetime, timezone, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing import AdvertiserTier, TierChangeTrigger, TierConfig, TierHistory, TIER_ORDER
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.models.audit import AuditAction
from app.services.audit_service import log_audit_event


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def get_active_configs(db: AsyncSession) -> list[TierConfig]:
    """Load all active tier configs ordered by sort_order."""
    result = await db.execute(
        select(TierConfig)
        .where(TierConfig.is_active.is_(True))
        .order_by(TierConfig.sort_order)
    )
    return list(result.scalars().all())


async def get_advertiser_metrics(db: AsyncSession, user_id: UUID) -> dict:
    """Return 30-day order metrics for an advertiser.

    Returns dict with completed_orders_30d, total_orders_30d, completion_rate.
    Reuses the same query logic as evaluate_advertiser() but returns raw metrics.
    """
    now = _utc_now_naive()
    thirty_days_ago = now - timedelta(days=30)

    total_result = await db.execute(
        select(func.count(Order.id))
        .where(Order.advertiser_id == user_id)
        .where(Order.created_at >= thirty_days_ago)
    )
    total_orders_30d = total_result.scalar() or 0

    completed_result = await db.execute(
        select(func.count(Order.id))
        .where(Order.advertiser_id == user_id)
        .where(Order.status == OrderStatus.COMPLETED)
        .where(Order.created_at >= thirty_days_ago)
    )
    completed_orders_30d = completed_result.scalar() or 0

    completion_rate = completed_orders_30d / total_orders_30d if total_orders_30d > 0 else 0.0

    return {
        "completed_orders_30d": completed_orders_30d,
        "total_orders_30d": total_orders_30d,
        "completion_rate": completion_rate,
    }


async def evaluate_advertiser(db: AsyncSession, user_id: UUID) -> AdvertiserTier:
    """Evaluate which tier an advertiser qualifies for based on 30-day metrics.

    Criteria:
    - completed_orders: count of COMPLETED orders in 30-day window
    - completion_rate: completed / total orders in 30-day window
    - Highest qualifying tier is returned (iterate from highest sort_order down)
    """
    metrics = await get_advertiser_metrics(db, user_id)
    completed_orders = metrics["completed_orders_30d"]
    completion_rate = metrics["completion_rate"]

    # Load active tier configs, iterate from highest to lowest
    configs = await get_active_configs(db)
    configs_desc = sorted(configs, key=lambda c: c.sort_order, reverse=True)

    for config in configs_desc:
        if (completed_orders >= config.min_orders_30d
                and completion_rate >= config.min_completion_rate):
            return config.tier_level

    # Fallback to BRONZE (should always match since Bronze has min_orders_30d=0)
    return AdvertiserTier.BRONZE


async def assign_tier(
    db: AsyncSession,
    user_id: UUID,
    new_tier: AdvertiserTier,
    trigger: TierChangeTrigger,
    triggered_by_id: Optional[UUID] = None,
    reason: Optional[str] = None,
) -> TierHistory:
    """Assign a new tier to an advertiser.

    Updates User.advertiser_tier, writes TierHistory entry and AuditLog entry.
    Uses db.flush() only — caller owns the commit.

    Raises ValueError if new_tier == current tier (callers must check first).
    """
    # Load the user
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one()

    # Normalize old_tier to enum (SQLAlchemy may return raw string)
    raw_old_tier = user.advertiser_tier
    old_tier = AdvertiserTier(raw_old_tier) if isinstance(raw_old_tier, str) else raw_old_tier

    if new_tier == old_tier:
        raise ValueError(f"Advertiser already at tier {old_tier.value}")

    user.advertiser_tier = new_tier
    await db.flush()

    # Write tier history
    history = TierHistory(
        user_id=user_id,
        old_tier=old_tier,
        new_tier=new_tier,
        trigger=trigger,
        triggered_by_id=triggered_by_id,
        reason=reason,
    )
    db.add(history)
    await db.flush()

    # Determine audit action
    old_idx = TIER_ORDER.index(old_tier)
    new_idx = TIER_ORDER.index(new_tier)
    action = AuditAction.TIER_PROMOTED if new_idx > old_idx else AuditAction.TIER_DEMOTED

    # Resolve triggering user info for audit log
    audit_user_id: Optional[str] = None
    audit_user_name: Optional[str] = None
    audit_user_role: Optional[str] = None
    if triggered_by_id:
        tb_result = await db.execute(select(User).where(User.id == triggered_by_id))
        tb_user = tb_result.scalar_one_or_none()
        if tb_user:
            audit_user_id = str(tb_user.id)
            audit_user_name = tb_user.discord_username
            audit_user_role = tb_user.role.value if tb_user.role else None

    # Write audit log
    await log_audit_event(
        db=db,
        action=action,
        user_id=audit_user_id,
        user_name=audit_user_name,
        user_role=audit_user_role,
        resource_type="user",
        resource_id=str(user_id),
        resource_name=user.discord_username,
        details={
            "old_tier": old_tier.value,
            "new_tier": new_tier.value,
            "trigger": trigger.value,
            "reason": reason,
        },
    )

    return history


async def get_grace_period_entry(db: AsyncSession, user_id: UUID) -> TierHistory | None:
    """Return the most recent grace-period marker for this advertiser, if any.

    A grace marker is a TierHistory entry where old_tier == new_tier
    AND trigger == SCHEDULED_EVALUATION AND created_at within last 7 days.
    """
    seven_days_ago = _utc_now_naive() - timedelta(days=7)
    result = await db.execute(
        select(TierHistory)
        .where(
            TierHistory.user_id == user_id,
            TierHistory.trigger == TierChangeTrigger.SCHEDULED_EVALUATION,
            TierHistory.old_tier == TierHistory.new_tier,
            TierHistory.created_at >= seven_days_ago,
        )
        .order_by(TierHistory.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def is_in_grace_period(db: AsyncSession, user_id: UUID) -> bool:
    """Return True if the advertiser has an active grace period marker."""
    entry = await get_grace_period_entry(db, user_id)
    return entry is not None


async def create_grace_marker(
    db: AsyncSession,
    user_id: UUID,
    current_tier: AdvertiserTier,
    reason: str,
) -> TierHistory:
    """Create a grace-period marker in TierHistory.

    Uses old_tier == new_tier (same tier) with trigger=SCHEDULED_EVALUATION
    to signal grace period started. Uses db.flush() only.
    """
    marker = TierHistory(
        user_id=user_id,
        old_tier=current_tier,
        new_tier=current_tier,
        trigger=TierChangeTrigger.SCHEDULED_EVALUATION,
        reason=reason,
    )
    db.add(marker)
    await db.flush()
    return marker


def validate_configs(configs: list[dict]) -> None:
    """Validate tier configs for monotonicity.

    Checks:
    - min_orders_30d must be strictly increasing by sort_order
    - min_completion_rate must be non-decreasing by sort_order

    Args:
        configs: list of dicts with 'sort_order', 'min_orders_30d',
                 and optionally 'min_completion_rate' keys.

    Raises:
        ValueError: if constraints are violated.
    """
    sorted_configs = sorted(configs, key=lambda c: c["sort_order"])
    for i in range(1, len(sorted_configs)):
        if sorted_configs[i]["min_orders_30d"] <= sorted_configs[i - 1]["min_orders_30d"]:
            raise ValueError(
                f"min_orders_30d must be strictly increasing across tiers. "
                f"sort_order {sorted_configs[i]['sort_order']} "
                f"({sorted_configs[i]['min_orders_30d']}) must be greater than "
                f"sort_order {sorted_configs[i-1]['sort_order']} "
                f"({sorted_configs[i-1]['min_orders_30d']})"
            )
        prev_rate = sorted_configs[i - 1].get("min_completion_rate")
        curr_rate = sorted_configs[i].get("min_completion_rate")
        if prev_rate is not None and curr_rate is not None and curr_rate < prev_rate:
            raise ValueError(
                f"min_completion_rate must be non-decreasing across tiers. "
                f"sort_order {sorted_configs[i]['sort_order']} "
                f"({curr_rate}) must be >= "
                f"sort_order {sorted_configs[i-1]['sort_order']} "
                f"({prev_rate})"
            )
