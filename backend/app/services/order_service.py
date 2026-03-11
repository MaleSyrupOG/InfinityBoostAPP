import logging

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from uuid import UUID
from datetime import datetime, timezone

from app.models.order import Order, OrderStatus
from app.models.service import Service
from app.models.user import User

_logger = logging.getLogger(__name__)

_MAX_ORDER_NUMBER_RETRIES = 5


async def generate_order_number(db: AsyncSession) -> str:
    """Generate a unique order number like WOW-0001.

    Uses MAX(order_number) + 1 instead of COUNT(*) to avoid collisions
    with deleted rows, and the caller must handle IntegrityError retries
    at commit time since the unique constraint on order_number is the
    ultimate arbiter of uniqueness.
    """
    result = await db.execute(
        text(
            "SELECT MAX(CAST(SUBSTRING(order_number FROM 5) AS INTEGER)) FROM orders"
        )
    )
    max_num = result.scalar() or 0
    return f"WOW-{max_num + 1:04d}"


async def calculate_order_total(
    service: Service,
    region: str,
    selected_options: dict | None
) -> int:
    """Calculate total gold price based on service and options."""
    base_price = service.get_price(region)
    total = base_price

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
                num_value = int(opt_value)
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
