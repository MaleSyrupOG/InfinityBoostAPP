from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID
from datetime import datetime, timezone

from app.models.order import Order, OrderStatus
from app.models.service import Service
from app.models.user import User


async def generate_order_number(db: AsyncSession) -> str:
    """Generate a unique order number like WOW-0001."""
    result = await db.execute(select(func.count(Order.id)))
    count = result.scalar() or 0
    return f"WOW-{count + 1:04d}"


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
                        total = int(total * modifier)
                        break

            elif option.option_type.value == "number" and option.price_per_unit:
                # Add price per unit
                total += int(opt_value) * option.price_per_unit

            elif option.option_type.value == "boolean" and opt_value and option.boolean_price:
                # Add boolean addon price
                total += option.boolean_price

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
    # If order has advertiser: Server gets 5% (booster 65% + advertiser 30%)
    # If order has no advertiser: Server gets 35% (booster 65%)
    gold_with_advertiser = await db.execute(
        text("SELECT COALESCE(SUM(total_gold), 0) FROM orders WHERE status::text = 'COMPLETED' AND advertiser_id IS NOT NULL")
    )
    gold_with_adv = int(gold_with_advertiser.scalar() or 0)

    gold_without_advertiser = await db.execute(
        text("SELECT COALESCE(SUM(total_gold), 0) FROM orders WHERE status::text = 'COMPLETED' AND advertiser_id IS NULL")
    )
    gold_without_adv = int(gold_without_advertiser.scalar() or 0)

    # 5% from orders with advertiser + 35% from orders without advertiser
    net_gold = int(gold_with_adv * 0.05) + int(gold_without_adv * 0.35)
    total_gold = gold_with_adv + gold_without_adv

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
