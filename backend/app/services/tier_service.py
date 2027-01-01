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
from app.services.auth import has_role
from app.validation import refuse_out_of_order
from app.wording import counted, percent


# What an order has to cost to count for a tier, of a customer or of an advertiser, and for a milestone
SMALLEST_THAT_COUNTS = 10_000
WHAT_COUNTS = f"Orders of {SMALLEST_THAT_COUNTS:,}g or more count"


def costs_enough():
    """Condition on Order: it counts, once it is completed. What it costs is its gold and the balance that paid a part of it
    (Order.booster_pay_base). Whatever counts orders for a tier or a milestone asks here."""
    return Order.total_gold + Order.affiliate_balance_used + Order.loyalty_balance_used >= SMALLEST_THAT_COUNTS


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def get_active_configs(db: AsyncSession, *, lock: bool = False) -> list[TierConfig]:
    """Load all active tier configs ordered by sort_order. lock: for who is going to change one."""
    query = select(TierConfig).where(TierConfig.is_active.is_(True)).order_by(TierConfig.sort_order)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return list(await db.scalars(query))


async def get_tier_config(db: AsyncSession, tier: AdvertiserTier | str) -> TierConfig:
    """The settings of the tier of an advertiser: how it is called and what it earns."""
    return (await db.scalars(select(TierConfig).where(TierConfig.tier_level == AdvertiserTier(tier)))).one()


def how_to_reach(config: TierConfig) -> str:
    """How an advertiser gets to a tier, as every page and message says it. evaluate_advertiser is what decides it."""
    if config.tier_level == AdvertiserTier.BRONZE:
        return "From the start"
    if config.min_orders_30d is None:
        return "Given by an admin"
    orders = f"{counted(config.min_orders_30d, 'completed order')} in 30 days"
    return orders + (f", with a completion rate of {percent(config.min_completion_rate * 100)}" if config.min_completion_rate else "")


def next_by_orders(configs: list[TierConfig], current: TierConfig) -> TierConfig | None:
    """The next tier that the orders of an advertiser lead to. None if only an admin gives the ones above."""
    above = (c for c in configs if c.sort_order > current.sort_order and c.min_orders_30d is not None)
    return min(above, key=lambda c: c.sort_order, default=None)


def is_a_change():
    """Condition on TierHistory: a tier changed. Before, a warning that nothing followed left marks there with the same tier."""
    return TierHistory.old_tier != TierHistory.new_tier


async def get_advertiser_metrics(db: AsyncSession, user_id: UUID) -> dict:
    """Return 30-day order metrics for an advertiser, of the orders that count (costs_enough).

    Returns dict with completed_orders_30d, total_orders_30d, completion_rate.
    Reuses the same query logic as evaluate_advertiser() but returns raw metrics.
    """
    now = _utc_now_naive()
    thirty_days_ago = now - timedelta(days=30)

    total_result = await db.execute(
        select(func.count(Order.id))
        .where(Order.advertiser_id == user_id, costs_enough())
        .where(Order.created_at >= thirty_days_ago)
    )
    total_orders_30d = total_result.scalar() or 0

    completed_result = await db.execute(
        select(func.count(Order.id))
        .where(Order.advertiser_id == user_id, costs_enough())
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
    - completed_orders: count of COMPLETED orders in 30-day window, of the ones that count (costs_enough)
    - completion_rate: completed / total of those orders in 30-day window
    - Highest qualifying tier is returned (iterate from highest sort_order down)
    """
    return _tier_of(await get_advertiser_metrics(db, user_id), await get_active_configs(db))


def _tier_of(metrics: dict, configs: list[TierConfig]) -> AdvertiserTier:
    """The tier that these orders lead to."""
    completed_orders = metrics["completed_orders_30d"]
    completion_rate = metrics["completion_rate"]

    # Iterate from highest to lowest
    configs_desc = sorted(configs, key=lambda c: c.sort_order, reverse=True)

    for config in configs_desc:
        if (config.min_orders_30d is not None  # an admin gives the others
                and completed_orders >= config.min_orders_30d
                and completion_rate >= config.min_completion_rate):
            return config.tier_level

    # Fallback to BRONZE (should always match since Bronze has min_orders_30d=0)
    return AdvertiserTier.BRONZE


async def config_of(db: AsyncSession, who: User, configs: list[TierConfig]) -> TierConfig | None:
    """The settings that an advertiser has with these: the ones of their tier, or of the one that their orders lead to if it is higher, which is
    theirs with the next one that they complete. None: they bring no customers, although every account has a tier."""
    if not has_role(who, "advertiser"):
        return None
    tier = max(AdvertiserTier(who.advertiser_tier), _tier_of(await get_advertiser_metrics(db, who.id), configs), key=TIER_ORDER.index)
    return next((config for config in configs if config.tier_level == tier), None)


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


def validate_configs(configs: list[dict]) -> None:
    """Each tier asks for more completed orders than the one before, and never for a lower completion rate.

    A tier that only an admin gives (no min_orders_30d) asks for nothing.

    Args:
        configs: list of dicts with 'name', 'sort_order', 'min_orders_30d' and 'min_completion_rate'.

    Raises:
        ValueError: with the reason, for the admin who changes them.
    """
    reached = sorted((c for c in configs if c["min_orders_30d"] is not None), key=lambda c: c["sort_order"])
    refuse_out_of_order([(c["name"], c["min_orders_30d"]) for c in reached])
    for lower, tier in zip(reached, reached[1:]):
        if tier["min_completion_rate"] < lower["min_completion_rate"]:
            raise ValueError(
                f"{tier['name']} cannot ask for a lower completion rate than {lower['name']}: "
                f"{percent(tier['min_completion_rate'] * 100)} is less than {percent(lower['min_completion_rate'] * 100)}"
            )
