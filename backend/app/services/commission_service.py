"""Commission calculation functions.

calculate_commission() and format_rate_display() are pure functions with no
app imports. get_rate_bp() is a bridge helper that imports from app.models.marketing
to convert tier float rates to integer basis points.
"""

from sqlalchemy import select
from app.models.marketing import get_advertiser_rate, TierConfig


def calculate_commission(gold: int, rate_bp: int) -> int:
    """Calculate commission amount from gold and rate in basis points.

    Example: calculate_commission(10000, 2500) → 2500
    (10000 gold × 25.00% = 2500 gold)

    Floor division ensures the platform retains the rounding benefit.
    """
    return gold * rate_bp // 10000


def get_rate_bp(tier, config_rate_bp: int | None = None) -> int:
    """Return the commission rate in basis points for a tier.

    If config_rate_bp is provided (from tier_configs table), use it directly.
    Otherwise fall back to the hardcoded ADVERTISER_TIERS dict.
    """
    if config_rate_bp is not None:
        return config_rate_bp
    return int(get_advertiser_rate(tier) * 10000)


def order_rate_bp(order, tier) -> int:
    """Prefer the agreed rate at creation, then the legacy completion snapshot."""
    if order.advertiser_commission_rate_bp is not None:
        return order.advertiser_commission_rate_bp
    if order.commission_rate_at_completion is not None:
        return round(order.commission_rate_at_completion * 10000)
    return get_rate_bp(tier)


async def get_rate_bp_from_config(db, tier) -> int:
    """Read commission rate from tier_configs table, falling back to ADVERTISER_TIERS dict.

    Primary source: tier_configs table (DB).
    Fallback: ADVERTISER_TIERS dict (hardcoded).
    """
    result = await db.execute(
        select(TierConfig.commission_rate_bp)
        .where(TierConfig.tier_level == tier)
        .where(TierConfig.is_active.is_(True))
    )
    rate_bp = result.scalar()
    if rate_bp is not None:
        return rate_bp
    return get_rate_bp(tier)


def format_rate_display(rate_bp: int) -> str:
    """Format basis points as a percentage display string.

    Example: format_rate_display(2500) → "25.00%"
    """
    return f"{rate_bp / 100:.2f}%"
