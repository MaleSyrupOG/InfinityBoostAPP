import logging
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from uuid import UUID
from datetime import datetime, timezone

from app.models.marketing import CustomerLoyaltyTierConfig, FlashSale, normalize_customer_tier
from app.models.order import Order, OrderStatus
from app.models.service import Service
from app.models.user import User
from app.services.marketing_service import marketing_service

_logger = logging.getLogger(__name__)

_MAX_ORDER_NUMBER_RETRIES = 5


async def generate_order_number(db: AsyncSession) -> str:
    """Generate a unique order number like WOW-0001.

    Uses a PostgreSQL sequence (order_number_seq) for atomic, collision-free
    number generation.  Two concurrent transactions will always receive
    different numbers without requiring retries.
    """
    result = await db.execute(text("SELECT nextval('order_number_seq')"))
    next_num = result.scalar()
    return f"WOW-{next_num:04d}"


@dataclass(frozen=True)
class OrderPrice:
    """What a service costs before balances and the loyalty discount."""
    total: int
    full: int  # the same choice without the sale
    sale: FlashSale | None


def _sale_price(price: int, sale: FlashSale) -> int:
    if sale.discount_type == "percentage":
        return price * (100 - sale.discount_value) // 100
    return max(0, price - sale.discount_value)


async def calculate_order_total(
    db: AsyncSession, service: Service, region: str, selected_options: dict | None
) -> OrderPrice:
    """The one price of a service: shown before buying and charged in the order.

    The sale is on the service itself, as its page shows it. The options cost what they say: a choice
    multiplies the reduced price, and runs or extras add their own.
    """
    sale = await marketing_service.get_flash_sale_for_service(db, service.id, service.category.value)
    price = service.get_price(region)
    full = _add_options(price, service, selected_options)
    total = _add_options(_sale_price(price, sale), service, selected_options) if sale else full
    return OrderPrice(total=total, full=full, sale=sale)


async def charge_order_total(
    db: AsyncSession, service: Service, region: str, selected_options: dict | None
) -> OrderPrice:
    """The price of an order that is being created. Counts the use of the sale in its transaction."""
    while True:
        price = await calculate_order_total(db, service, region, selected_options)
        # Not counted: somebody took the last use just now, so the sale no longer applies.
        if price.sale is None or await marketing_service.use_flash_sale(db, price.sale.id):
            return price


@dataclass(frozen=True)
class TierDiscount:
    percentage: int
    tier: str
    gold: int


async def loyalty_tier_discount(db: AsyncSession, customer: User, total_gold: int) -> TierDiscount | None:
    """What the loyalty tier takes off an order, on what is left after the sale and the balances."""
    if not customer.customer_loyalty_tier:
        return None
    tier = normalize_customer_tier(customer.customer_loyalty_tier)
    percentage = await db.scalar(
        select(CustomerLoyaltyTierConfig.discount_percentage).where(
            CustomerLoyaltyTierConfig.tier_level == tier,
            CustomerLoyaltyTierConfig.is_active == True,  # noqa: E712
        )
    ) or 0
    gold = min(total_gold * percentage // 100, total_gold)
    return TierDiscount(percentage, tier.value, gold) if gold > 0 else None


def _add_options(total: int, service: Service, selected_options: dict | None) -> int:
    if selected_options and service.options:
        for option in service.options:
            opt_value = selected_options.get(option.name)
            if opt_value is None:
                continue

            if option.option_type.value == "select" and option.choices:
                # Find selected choice and apply modifier
                choices = option.choices.get("items", [])
                for choice in choices:
                    if choice.get("value") == opt_value:
                        modifier = choice.get("price_modifier", 1.0)
                        if modifier <= 0:
                            raise ValueError(
                                f"Invalid price modifier {modifier} for option '{option.name}': must be positive"
                            )
                        total = int(total * modifier)
                        break

            elif option.option_type.value == "number" and option.price_per_unit:
                # Validate number is within allowed bounds
                try:
                    num_value = int(opt_value)
                except (TypeError, ValueError, OverflowError):
                    raise ValueError(f"Value for option '{option.name}' must be a number") from None
                if option.min_value is not None and num_value < option.min_value:
                    raise ValueError(
                        f"Value {num_value} for option '{option.name}' is below minimum {option.min_value}"
                    )
                if option.max_value is not None and num_value > option.max_value:
                    raise ValueError(
                        f"Value {num_value} for option '{option.name}' exceeds maximum {option.max_value}"
                    )
                total += num_value * option.price_per_unit

            elif option.option_type.value == "boolean" and opt_value and option.boolean_price:
                # Add boolean addon price
                total += option.boolean_price

    # Ensure total never goes negative (e.g. from misconfigured modifiers)
    if total < 0:
        raise ValueError(f"Calculated order total is negative ({total}): check service pricing configuration")

    return total


async def get_order_stats(db: AsyncSession) -> dict:
    """Get order statistics for admin dashboard."""
    from sqlalchemy import text

    # Total orders
    total_result = await db.execute(select(func.count()).select_from(Order))
    total_orders = total_result.scalar() or 0

    # Orders by status - use raw SQL to avoid enum mismatch issues
    status_counts = {}
    status_result = await db.execute(
        text("SELECT status::text, COUNT(*) FROM orders GROUP BY status")
    )
    for row in status_result:
        # Normalize to lowercase for consistency
        status_key = row[0].lower() if row[0] else 'unknown'
        status_counts[status_key] = row[1]

    # Ensure all expected statuses exist in the dict
    for status_name in ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']:
        if status_name not in status_counts:
            status_counts[status_name] = 0

    # Net gold earned (server cut from completed orders)
    # Booster gets 65%. Advertiser gets dynamic rate (stored in commission_rate_at_completion).
    # Platform gets remainder: 1 - 0.65 - advertiser_rate (or 35% if no advertiser).
    net_gold_result = await db.execute(
        text("""
            SELECT COALESCE(SUM(
                CASE
                    WHEN advertiser_id IS NOT NULL THEN
                        total_gold * (1.0 - 0.65 - COALESCE(commission_rate_at_completion, 0.25))
                    ELSE
                        total_gold * 0.35
                END
            ), 0)
            FROM orders WHERE status::text = 'COMPLETED'
        """)
    )
    net_gold = int(net_gold_result.scalar() or 0)

    # Orders today (using date comparison)
    # Use naive UTC datetimes because created_at is TIMESTAMP WITHOUT TIME ZONE
    # and asyncpg rejects tz-aware values against naive columns.
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    today_end = today_start.replace(hour=23, minute=59, second=59, microsecond=999999)
    today_result = await db.execute(
        select(func.count()).select_from(Order).where(
            Order.created_at >= today_start,
            Order.created_at <= today_end
        )
    )
    orders_today = today_result.scalar() or 0

    return {
        "total_orders": total_orders,
        "orders_by_status": status_counts,
        "total_gold_earned": net_gold,
        "orders_today": orders_today
    }
