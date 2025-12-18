from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID
from datetime import datetime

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
    # Total orders
    total_result = await db.execute(select(func.count(Order.id)))
    total_orders = total_result.scalar() or 0

    # Orders by status
    status_counts = {}
    for status in OrderStatus:
        result = await db.execute(
            select(func.count(Order.id)).where(Order.status == status)
        )
        status_counts[status.value] = result.scalar() or 0

    # Total gold earned (completed orders)
    gold_result = await db.execute(
        select(func.sum(Order.total_gold)).where(Order.status == OrderStatus.COMPLETED)
    )
    total_gold = gold_result.scalar() or 0

    # Orders today
    today = datetime.utcnow().date()
    today_result = await db.execute(
        select(func.count(Order.id)).where(
            func.date(Order.created_at) == today
        )
    )
    orders_today = today_result.scalar() or 0

    return {
        "total_orders": total_orders,
        "orders_by_status": status_counts,
        "total_gold_earned": total_gold,
        "orders_today": orders_today
    }
