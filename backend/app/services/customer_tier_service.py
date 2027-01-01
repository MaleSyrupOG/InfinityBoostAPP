"""Customer loyalty tier evaluation and assignment service.

All functions use db.flush() only — the caller owns the commit.
Customer loyalty tiers are based on the lifetime count of the completed orders that count (tier_service.costs_enough).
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
from app.services.tier_service import costs_enough

# Why a tier changed when its customer looked at it, for them and for the admins: they had the orders of a higher one
HAD_THE_ORDERS = "Promoted for the orders completed so far"
_BEFORE = "Self-healing promotion on tier endpoint access"  # how it was saved until 2026-12-31


def reason_shown(saved: Optional[str]) -> Optional[str]:
    """Why a tier changed, in words that its customer understands."""
    return HAD_THE_ORDERS if saved == _BEFORE else saved


async def get_active_loyalty_configs(db: AsyncSession, *, lock: bool = False) -> list[CustomerLoyaltyTierConfig]:
    """Load all active customer loyalty tier configs ordered by sort_order. lock: for who is going to change one."""
    query = (
        select(CustomerLoyaltyTierConfig)
        .where(CustomerLoyaltyTierConfig.is_active.is_(True))
        .order_by(CustomerLoyaltyTierConfig.sort_order)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return list(await db.scalars(query))


async def orders_that_count(db: AsyncSession, user_id: UUID) -> int:
    """How many completed orders of a customer count for their tier and for their milestones, since the first one."""
    return (await order_totals(db, user_id))["orders_that_count"]


async def evaluate_customer_loyalty(db: AsyncSession, user_id: UUID) -> CustomerLoyaltyTier:
    """Evaluate which loyalty tier a customer qualifies for based on their completed orders that count."""
    return tier_of_orders(await orders_that_count(db, user_id), await get_active_loyalty_configs(db))


def tier_of_orders(completed: int, configs: list[CustomerLoyaltyTierConfig]) -> CustomerLoyaltyTier:
    """The tier that so many completed orders give, of the ones that count."""
    for config in sorted(configs, key=lambda c: c.sort_order, reverse=True):
        if completed >= config.min_completed_orders:
            return config.tier_level
    return CustomerLoyaltyTier.BRONZE


def tier_shown(given: object, completed: int, configs: list[CustomerLoyaltyTierConfig]) -> CustomerLoyaltyTier:
    """The tier that a customer reads on their page: the one that they have, or the one of their orders if it is higher."""
    return max(normalize_customer_tier(given), tier_of_orders(completed, configs), key=CUSTOMER_TIER_ORDER.index)


async def config_of(db: AsyncSession, who: User, configs: list[CustomerLoyaltyTierConfig]) -> CustomerLoyaltyTierConfig | None:
    """The settings that a customer has with these: the ones of the tier that they read on their page."""
    tier = tier_shown(who.customer_loyalty_tier, await orders_that_count(db, who.id), configs)
    return next((config for config in configs if config.tier_level == tier), None)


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


async def order_totals(db: AsyncSession, user_id: UUID | None) -> dict[str, int]:
    """How many orders a customer has made and completed, and the gold of the completed ones: their price, with what they paid with balance.
    `orders_that_count`: the completed ones that count for a tier and for a milestone. None: nobody yet. Whatever counts their orders asks here."""
    row = (await db.execute(
        select(
            func.count(Order.id).label("total_orders"),
            func.count(Order.id).filter(Order.status == OrderStatus.COMPLETED).label("completed_orders"),
            func.count(Order.id).filter(Order.status == OrderStatus.COMPLETED, costs_enough()).label("orders_that_count"),
            func.coalesce(func.sum(Order.total_gold).filter(Order.status == OrderStatus.COMPLETED), 0).label("total_gold_spent"),
        ).where(Order.customer_id == user_id)
    )).one()
    return dict(row._mapping)


async def tier_progress(db: AsyncSession, user: User | None) -> dict:
    """The tier of a customer, what it takes off and what the next one asks for, with their orders: their page and /profile show this.

    None is somebody who has not ordered yet. Whoever has the orders of a higher tier gets it now, in case that the end of
    an order did not give it.
    """
    configs = await get_active_loyalty_configs(db)
    totals = await order_totals(db, user.id if user else None)
    count = totals["orders_that_count"]

    current_tier = normalize_customer_tier(user.customer_loyalty_tier) if user else CustomerLoyaltyTier.BRONZE
    if user:
        shown = tier_shown(current_tier, count, configs)
        if shown != current_tier:
            await assign_customer_tier(
                db=db, user_id=user.id, new_tier=shown, trigger=TierChangeTrigger.ORDER_COMPLETION,
                reason=HAD_THE_ORDERS,
            )
            current_tier = shown
    current_idx = CUSTOMER_TIER_ORDER.index(current_tier)
    current_config = next((c for c in configs if c.tier_level == current_tier), None)

    next_config = None
    orders_progress_pct = 100.0
    if current_idx + 1 < len(CUSTOMER_TIER_ORDER):
        next_config = next((c for c in configs if c.tier_level == CUSTOMER_TIER_ORDER[current_idx + 1]), None)
    if next_config:
        # Progress between current tier threshold and next tier threshold
        current_threshold = current_config.min_completed_orders if current_config else 0
        span = next_config.min_completed_orders - current_threshold
        if span > 0:
            orders_progress_pct = min(100.0, max(0.0, (count - current_threshold) / span * 100))

    return {
        "current_tier": current_tier.value,
        "current_tier_display": current_config.display_name if current_config else current_tier.value.capitalize(),
        "current_color": current_config.color if current_config else "#CD7F32",
        "current_discount": current_config.discount_percentage if current_config else 0,
        **totals,
        "next_tier": next_config.tier_level.value if next_config else None,
        "next_tier_display": next_config.display_name if next_config else None,
        "next_tier_orders_required": next_config.min_completed_orders if next_config else None,
        "orders_left": max(0, next_config.min_completed_orders - count) if next_config else None,
        "orders_progress_pct": orders_progress_pct,
        "tier_benefits": [{
            "tier": config.tier_level.value, "display_name": config.display_name, "color": config.color,
            "min_completed_orders": config.min_completed_orders, "discount_percentage": config.discount_percentage,
            "is_current": config is current_config, "is_next": config is next_config,
        } for config in configs],
    }
