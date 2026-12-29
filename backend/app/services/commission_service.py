"""What an advertiser earns with the orders that they bring.

The rate of each tier is in tier_configs and nowhere else: an admin changes it in the panel. An order saves the one of
the day it was made, and keeps it whatever changes later.
"""

import json
from typing import Iterable

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.marketing import AFFILIATE_TIERS, AdvertiserTier, TierConfig
from app.models.order import Order, OrderStatus
from app.models.user import User


def calculate_commission(gold: int, rate_bp: int) -> int:
    """Calculate commission amount from gold and rate in basis points.

    Example: calculate_commission(10000, 2500) → 2500
    (10000 gold × 25.00% = 2500 gold)

    Floor division ensures the platform retains the rounding benefit.
    """
    return gold * rate_bp // 10000


async def tier_rates(db: AsyncSession) -> dict[AdvertiserTier, int]:
    """What an advertiser earns now in each tier, in basis points."""
    rows = await db.execute(select(TierConfig.tier_level, TierConfig.commission_rate_bp))
    return {tier: rate_bp for tier, rate_bp in rows}


async def tier_rate(db: AsyncSession, tier: AdvertiserTier | str) -> int:
    """What an advertiser of this tier earns now: the rate that their next order saves."""
    return (await tier_rates(db))[AdvertiserTier(tier)]


def order_rate_bp(order, current_rate_bp: int) -> int:
    """The rate that an order saved: when it was made or, for the oldest ones, when it was completed.

    current_rate_bp is what its advertiser earns now, for an order that saved none.
    """
    if order.advertiser_commission_rate_bp is not None:
        return order.advertiser_commission_rate_bp
    if order.commission_rate_at_completion is not None:
        return round(order.commission_rate_at_completion * 10000)
    return current_rate_bp


def order_rate_column():
    """What order_rate_bp gives. Column for a query on Order."""
    current = (
        select(TierConfig.commission_rate_bp).join(User, User.advertiser_tier == TierConfig.tier_level)
        .where(User.id == Order.advertiser_id).correlate(Order).scalar_subquery()
    )
    return sa.func.coalesce(
        Order.advertiser_commission_rate_bp,
        sa.cast(sa.func.round(Order.commission_rate_at_completion * 10000), sa.BigInteger), current,
    )


def order_commission(order, current_rate_bp: int) -> int:
    """What an order gives its advertiser: a part of the gold paid once it is completed, and of its price until then."""
    if order.status == OrderStatus.CANCELLED:
        return 0
    gold = order.gold_paid if order.status == OrderStatus.COMPLETED else order.total_gold
    return calculate_commission(gold, order_rate_bp(order, current_rate_bp))


async def advertiser_totals(db: AsyncSession, advertiser: User) -> dict[str, int]:
    """What an advertiser has earned, for the web and for Discord."""
    current_rate_bp = await tier_rate(db, advertiser.advertiser_tier)
    totals = dict.fromkeys(
        ("total_orders", "completed_orders", "total_gold_generated", "total_earnings", "pending_earnings"), 0
    )
    # Stream all rows so lifetime totals include the same period as payments.
    rows = await db.stream(
        select(
            Order.status, Order.total_gold, Order.gold_paid,
            Order.advertiser_commission_rate_bp, Order.commission_rate_at_completion,
        ).where(Order.advertiser_id == advertiser.id).execution_options(yield_per=500)
    )
    async for order in rows:
        totals["total_orders"] += 1
        totals["total_gold_generated"] += order.total_gold
        if order.status == OrderStatus.COMPLETED:
            totals["completed_orders"] += 1
            totals["total_earnings"] += order_commission(order, current_rate_bp)
        elif order.status in (OrderStatus.IN_PROGRESS, OrderStatus.ROLLING, OrderStatus.CONFIRMED):
            totals["pending_earnings"] += order_commission(order, current_rate_bp)

    paid_out = await db.scalar(
        select(sa.func.sum(AdvertiserPayment.amount)).where(
            AdvertiserPayment.advertiser_id == advertiser.id,
            AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value,
        )
    )
    totals["paid_out"] = int(paid_out or 0)
    totals["unpaid"] = max(0, totals["total_earnings"] - totals["paid_out"])
    return totals


async def waiting_commissions(db: AsyncSession, advertiser: User) -> list[tuple[sa.Row, int]]:
    """The completed orders whose whole commission nobody has sent to this advertiser, the oldest first, each one with what is left
    of it. `done_at` is when each one was completed. All of it is what advertiser_totals gives as unpaid, without what is on its way.

    A payout can name all of the orders that wait and be only a part of their gold: it is of the oldest ones that it names. What is
    over, or all of it if it names none, is of the oldest ones that still wait.
    """
    sent = (await db.execute(select(AdvertiserPayment.amount, AdvertiserPayment.order_ids).where(
        AdvertiserPayment.advertiser_id == advertiser.id, AdvertiserPayment.status != AdvertiserPaymentStatus.CANCELLED.value,
        sa.or_(AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value, AdvertiserPayment.sent_at.is_not(None)),
    ))).all()
    current_rate_bp = await tier_rate(db, advertiser.advertiser_tier)
    done_at = sa.func.coalesce(Order.completed_at, Order.created_at)
    orders = {str(order.id): order for order in await db.execute(
        select(
            Order.id, Order.order_number, Order.status, Order.total_gold, Order.gold_paid, Order.advertiser_commission_rate_bp,
            Order.commission_rate_at_completion, done_at.label("done_at"),
        ).where(Order.advertiser_id == advertiser.id, Order.status == OrderStatus.COMPLETED).order_by(done_at, Order.id)
    )}
    left = {one: order_commission(order, current_rate_bp) for one, order in orders.items()}

    def take(gold: int, some: Iterable[str]) -> int:
        """The gold is of these orders. Returns what is over."""
        for one in some:
            part = min(gold, left[one])
            left[one] -= part
            gold -= part
        return gold

    over = 0
    for gold, order_ids in sent:
        named = set(json.loads(order_ids)) if order_ids else set()
        over += take(gold, [one for one in orders if one in named])
    take(over, orders)
    return [(order, left[one]) for one, order in orders.items() if left[one] > 0]


def platform_rate_bp(rate_bp: int) -> int:
    """What is left for the platform of the price of an order, once the boosters and its advertiser have their parts."""
    return 10000 - get_settings().booster_earnings_rate_bp - rate_bp


def refuse_rate_at_a_loss(rate_bp: int) -> None:
    """Raise ValueError if the boosters and an advertiser with this rate would get more than the whole price.

    An order that an advertiser books pays nobody else for bringing the customer. The other kind of order, the one that the
    customer makes, is in refuse_reward_at_a_loss.
    """
    left = platform_rate_bp(rate_bp)
    if left < 0:
        raise ValueError(
            f"The boosters get {format_rate_display(get_settings().booster_earnings_rate_bp)} of the price, so an "
            f"advertiser can get {format_rate_display(rate_bp + left)} at most: with {format_rate_display(rate_bp)} "
            f"the platform would lose {format_rate_display(-left)} of each order"
        )


# What the best affiliate earns of an order.
HIGHEST_AFFILIATE_RATE_BP = 100 * max(tier["commission_rate"] for tier in AFFILIATE_TIERS.values())


def refuse_reward_at_a_loss(rate_bp: int) -> None:
    """Raise ValueError if the reward for a friend, which the two of them get, leaves the platform less than nothing.

    It is for an order that the customer makes, so no advertiser is in it. It counts with the highest affiliate, who can have
    brought the same customer. The limit of gold does not help: a small order does not reach it.
    """
    left = platform_rate_bp(HIGHEST_AFFILIATE_RATE_BP) - 2 * rate_bp
    if left < 0:
        boosters = get_settings().booster_earnings_rate_bp
        raise ValueError(
            f"The boosters get {boosters / 100:g}% of the price and an affiliate up to {HIGHEST_AFFILIATE_RATE_BP / 100:g}%, so "
            f"each of the two can get {(left + 2 * rate_bp) // 2 / 100:g}% at most: with {rate_bp / 100:g}% the platform would "
            f"lose {-left / 100:g}% of the order"
        )


def format_rate_display(rate_bp: int) -> str:
    """Format basis points as a percentage display string.

    Example: format_rate_display(2500) → "25.00%"
    """
    return f"{rate_bp / 100:.2f}%"
