"""Customer loyalty tier evaluation and assignment service.

All functions use db.flush() only — the caller owns the commit.
Customer loyalty tiers are based on lifetime completed order count.
Tiers can only go up, never down (no grace period or demotion).
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing import (
    CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerTierHistory,
    TierChangeTrigger, CUSTOMER_TIER_ORDER, normalize_customer_tier,
)
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.models.audit import AuditAction
from app.services.audit_service import log_audit_event


async def get_active_loyalty_configs(db: AsyncSession) -> list[CustomerLoyaltyTierConfig]:
    """Load all active customer loyalty tier configs ordered by sort_order."""
    result = await db.execute(
        select(CustomerLoyaltyTierConfig)
        .where(CustomerLoyaltyTierConfig.is_active.is_(True))
        .order_by(CustomerLoyaltyTierConfig.sort_order)
    )
    return list(result.scalars().all())


async def get_customer_completed_count(db: AsyncSession, user_id: UUID) -> int:
    """Count LIFETIME completed orders for a customer."""
    result = await db.execute(
        select(func.count(Order.id))
        .where(Order.customer_id == user_id)
        .where(Order.status == OrderStatus.COMPLETED)
    )
    return result.scalar() or 0


async def evaluate_customer_loyalty(db: AsyncSession, user_id: UUID) -> CustomerLoyaltyTier:
    """Evaluate which loyalty tier a customer qualifies for based on lifetime completed orders."""
    completed_count = await get_customer_completed_count(db, user_id)
    configs = await get_active_loyalty_configs(db)
    configs_desc = sorted(configs, key=lambda c: c.sort_order, reverse=True)
    for config in configs_desc:
        if completed_count >= config.min_completed_orders:
            return config.tier_level
    return CustomerLoyaltyTier.BRONZE


async def assign_customer_tier(
    db: AsyncSession,
    user_id: UUID,
    new_tier: CustomerLoyaltyTier,
    trigger: TierChangeTrigger,
    triggered_by_id: Optional[UUID] = None,
    reason: Optional[str] = None,
) -> CustomerTierHistory:
    """Assign a new loyalty tier to a customer.

    Updates User.customer_loyalty_tier, writes CustomerTierHistory and AuditLog.
    Uses db.flush() only — caller owns the commit.

    Raises ValueError if new_tier == current tier.
    """
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise ValueError(f"User not found: {user_id}")

    old_tier = normalize_customer_tier(user.customer_loyalty_tier)

    if new_tier == old_tier:
        raise ValueError(f"Customer already at tier {old_tier.value}")

    user.customer_loyalty_tier = new_tier
    await db.flush()

    history = CustomerTierHistory(
        user_id=user_id,
        old_tier=old_tier,
        new_tier=new_tier,
        trigger=trigger,
        triggered_by_id=triggered_by_id,
        reason=reason,
    )
    db.add(history)
    await db.flush()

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

    await log_audit_event(
        db=db,
        action=AuditAction.LOYALTY_TIER_PROMOTED,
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


def validate_loyalty_configs(configs: list[dict]) -> None:
    """Validate customer loyalty tier configs for monotonicity.

    min_completed_orders must be strictly increasing by sort_order.

    Raises ValueError if constraint is violated.
    """
    sorted_configs = sorted(configs, key=lambda c: c["sort_order"])
    for i in range(1, len(sorted_configs)):
        if sorted_configs[i]["min_completed_orders"] <= sorted_configs[i - 1]["min_completed_orders"]:
            raise ValueError(
                f"min_completed_orders must be strictly increasing across tiers. "
                f"sort_order {sorted_configs[i]['sort_order']} "
                f"({sorted_configs[i]['min_completed_orders']}) must be greater than "
                f"sort_order {sorted_configs[i-1]['sort_order']} "
                f"({sorted_configs[i-1]['min_completed_orders']})"
            )
