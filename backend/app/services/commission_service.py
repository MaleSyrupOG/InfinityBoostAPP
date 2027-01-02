"""What an advertiser earns with the orders that they bring.

The rate of each tier is in tier_configs and nowhere else: the owner changes it in the panel. An order saves the one of
the day it was made, and keeps it whatever changes later.
"""

import enum
import json
from collections import Counter, defaultdict
from datetime import datetime
from typing import Iterable, NamedTuple, Sequence
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.config import get_settings
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.marketing import AFFILIATE_TIERS, AdvertiserTier, TierConfig
from app.models.order import Order, OrderStatus, OrderTransitionHistory, _utc_now_naive
from app.models.user import User
from app.services.tier_service import SMALLEST_THAT_COUNTS
from app.wording import counted, percent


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


# The order whose commission this is: its advertiser kept it, or paid back what they had kept
OF_ORDER = sa.func.coalesce(AdvertiserPayment.kept_order_id, AdvertiserPayment.paid_back_order_id)
ENDED = (OrderStatus.COMPLETED, OrderStatus.CANCELLED)


async def paid_out(db: AsyncSession, *advertisers: UUID) -> dict[UUID, int]:
    """The gold of the confirmed payouts of each advertiser, or of these ones, less what they paid back.

    What they kept of an order that they collected counts once it is completed or cancelled. Until then it is the same gold as the
    commission that they will earn: counted before, it would be taken off what they are owed for other orders. What they paid back of
    it waits too, or that commission would be paid before the order is completed.
    """
    ended = sa.or_(OF_ORDER.is_(None), Order.status.in_(ENDED))
    whose = [AdvertiserPayment.advertiser_id.in_(advertisers)] if advertisers else []
    rows = await db.execute(
        select(AdvertiserPayment.advertiser_id, sa.func.sum(AdvertiserPayment.amount))
        .outerjoin(Order, Order.id == OF_ORDER)
        .where(AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value, ended, *whose)
        .group_by(AdvertiserPayment.advertiser_id)
    )
    return {one: int(gold) for one, gold in rows}


def settled(earned: int, paid: int) -> dict[str, int]:
    """What the platform owes to an advertiser, or they to it. Never both: the next payout takes the debt off by itself."""
    return {"unpaid": max(0, earned - paid), "owes": max(0, paid - earned)}


async def debts(db: AsyncSession, *advertisers: UUID) -> dict[UUID, int]:
    """The ones of these advertisers who owe gold, and how much. The same sum as advertiser_totals, for several at once."""
    paid = await paid_out(db, *advertisers) if advertisers else {}
    earned = {one: int(gold or 0) for one, gold in await db.execute(
        select(Order.advertiser_id, sa.func.sum(sa.func.floor(Order.gold_paid * order_rate_column() / 10000)))
        .where(Order.advertiser_id.in_(paid), Order.status == OrderStatus.COMPLETED).group_by(Order.advertiser_id)
    )} if paid else {}
    return {one: owes for one, gold in paid.items() if (owes := settled(earned.get(one, 0), gold)["owes"])}


async def _kept(db: AsyncSession, *which) -> dict[UUID, int]:
    rows = await db.execute(
        select(OF_ORDER, sa.func.sum(AdvertiserPayment.amount))
        .where(OF_ORDER.is_not(None), AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value, *which).group_by(OF_ORDER)
    )
    # Below zero if the hand-over was undone since they paid it back
    return {order_id: max(0, int(gold)) for order_id, gold in rows}


async def kept_of(db: AsyncSession, *orders: UUID) -> dict[UUID, int]:
    """What its advertiser kept of each one of these orders, if they did, less what they paid back of it."""
    return await _kept(db, OF_ORDER.in_(orders)) if orders else {}


async def kept_while_they_go_on(db: AsyncSession, advertiser_id: UUID) -> list[tuple[sa.Row, int]]:
    """The orders of this advertiser that have not ended, with what they have kept of each one. The oldest first."""
    kept = await _kept(db, AdvertiserPayment.advertiser_id == advertiser_id)
    orders = await db.execute(
        select(Order.id, Order.order_number).where(Order.id.in_(kept), Order.status.not_in(ENDED)).order_by(Order.created_at, Order.id)
    ) if kept else ()
    return [(order, kept[order.id]) for order in orders if kept[order.id]]


async def paid_commissions(db: AsyncSession, *which) -> set[str]:
    """The orders whose commission is in a confirmed payout, or was kept. Not if they paid all of it back: then it is paid again.
    `which`: conditions on AdvertiserPayment."""
    paid, kept = set(), await _kept(db, *which)
    for order_ids, kept_order_id in await db.execute(select(AdvertiserPayment.order_ids, AdvertiserPayment.kept_order_id).where(
        AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value, AdvertiserPayment.order_ids.is_not(None), *which,
    )):
        if kept_order_id is None or kept[kept_order_id]:
            paid.update(json.loads(order_ids))
    return paid


async def advertiser_totals(db: AsyncSession, advertiser: User) -> dict:
    """What an advertiser has earned, was paid and owes, for the web and for Discord."""
    current_rate_bp = await tier_rate(db, advertiser.advertiser_tier)
    totals = dict.fromkeys(("total_orders", "completed_orders", "total_gold_generated"), 0)
    kept, earned, not_done, had = await _kept(db, AdvertiserPayment.advertiser_id == advertiser.id), 0, 0, 0
    # Stream all rows so lifetime totals include the same period as payments.
    rows = await db.stream(
        select(
            Order.id, Order.status, Order.total_gold, Order.gold_paid,
            Order.advertiser_commission_rate_bp, Order.commission_rate_at_completion,
        ).where(Order.advertiser_id == advertiser.id).execution_options(yield_per=500)
    )
    async for order in rows:
        totals["total_orders"] += 1
        totals["total_gold_generated"] += order.total_gold
        if order.status == OrderStatus.COMPLETED:
            totals["completed_orders"] += 1
            earned += order_commission(order, current_rate_bp)
        else:
            commission = order_commission(order, current_rate_bp)
            theirs = min(kept.get(order.id, 0), commission)
            not_done += commission - theirs
            had += theirs

    totals["paid_out"] = (await paid_out(db, advertiser.id)).get(advertiser.id, 0)
    owed = settled(earned, totals["paid_out"])
    return {**totals, **owed, "commissions": {
        # The sum of commissions(), by the state of each one. What they have and is the commission of no order is not in it: they owe it
        CommissionState.NOT_DONE.value: not_done, CommissionState.WAITING.value: owed["unpaid"],
        CommissionState.PAID.value: max(0, earned - owed["unpaid"]) + had,
    }}


class CommissionState(str, enum.Enum):
    NOT_DONE = "not_done"  # its order goes on
    WAITING = "waiting"  # its order is completed, and they have not confirmed its payout
    PAID = "paid"


class Commission(NamedTuple):
    """What an order gives its advertiser, and what of it they have already."""
    gold: int
    paid: int
    is_done: bool

    @property
    def state(self) -> CommissionState | None:
        """None: it gives nothing, because it was cancelled or all of its gold went back."""
        if self.paid < self.gold:
            return CommissionState.WAITING if self.is_done else CommissionState.NOT_DONE
        return CommissionState.PAID if self.gold else None

    def is_in(self, state: CommissionState) -> bool:
        """One that was paid in part is in two."""
        return self.paid > 0 if state is CommissionState.PAID else self.state is state


async def commissions(db: AsyncSession, advertiser: User) -> dict[UUID, Commission]:
    """The commission of each order of this advertiser. advertiser_totals has their sums."""
    current_rate_bp = await tier_rate(db, advertiser.advertiser_tier)
    # Before what is left of the completed ones: one that ends in between would be completed with nothing left, which is paid
    orders = (await db.execute(select(
        Order.id, Order.status, Order.total_gold, Order.gold_paid, Order.advertiser_commission_rate_bp, Order.commission_rate_at_completion,
    ).where(Order.advertiser_id == advertiser.id))).all()
    kept = await _kept(db, AdvertiserPayment.advertiser_id == advertiser.id)
    left = {order.id: gold for order, gold in await waiting_commissions(db, advertiser, sent_counts=False)}
    found = {}
    for order in orders:
        gold, is_done = order_commission(order, current_rate_bp), order.status == OrderStatus.COMPLETED
        found[order.id] = Commission(gold, gold - left.get(order.id, 0) if is_done else min(kept.get(order.id, 0), gold), is_done)
    return found


def open_commission_filter():
    """As open_payout_filter of booster_payouts.py, for the payouts of the advertisers: what was sent is open until they confirm it or it is
    cancelled, also if its code ran out."""
    return sa.or_(
        sa.and_(AdvertiserPayment.status == AdvertiserPaymentStatus.PENDING.value, AdvertiserPayment.expires_at >= _utc_now_naive()),
        AdvertiserPayment.status == AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value,
        sa.and_(AdvertiserPayment.status == AdvertiserPaymentStatus.EXPIRED.value, AdvertiserPayment.sent_at.is_not(None)),
    )


async def orders_on_their_way(db: AsyncSession) -> set[str]:
    """The orders of the payouts that were sent to an advertiser and that they have not confirmed: no other payout can name them."""
    named = await db.scalars(select(AdvertiserPayment.order_ids).where(
        AdvertiserPayment.sent_at.is_not(None), AdvertiserPayment.order_ids.is_not(None),
        AdvertiserPayment.status.not_in([AdvertiserPaymentStatus.CONFIRMED.value, AdvertiserPaymentStatus.CANCELLED.value]),
    ))
    return {one for order_ids in named for one in json.loads(order_ids)}


class PaidBack(NamedTuple):
    """In the place of an order in waiting_commissions: gold that they paid back and that is the commission of none."""
    done_at: datetime
    id: None = None
    order_number: None = None


async def waiting_commissions(db: AsyncSession, advertiser: User, *, sent_counts: bool = True) -> list[tuple[sa.Row | PaidBack, int]]:
    """The completed orders whose whole commission nobody has sent to this advertiser, the oldest first, each one with what is left
    of it. `done_at` is when each one was completed. All of it is what advertiser_totals gives as unpaid, without what is on its way.
    `sent_counts` false: what is on its way waits too, until they confirm it, and then it is all that is unpaid.

    A payout can name all of the orders that wait and be only a part of their gold: it is of the oldest ones that it names. What is
    over, or all of it if it names none, is of the oldest ones that still wait. What they kept of an order, less what they paid back
    of it, is of that one, and a debt is taken off the oldest ones too. Any other gold that they paid back is owed again, of the last
    ones that were paid. If it is more than all that they were paid, because the hand-over that they had kept it of was undone, the
    rest is of no order (PaidBack), and it waits since they brought it or since that order ended.
    """
    return (await waiting_commissions_of(db, [advertiser], sent_counts=sent_counts))[advertiser.id]


async def waiting_commissions_of(
    db: AsyncSession, advertisers: Sequence[User], *, sent_counts: bool = True,
) -> dict[UUID, list[tuple[sa.Row | PaidBack, int]]]:
    """waiting_commissions of each of these advertisers, with the questions of one."""
    who = [one.id for one in advertisers]
    kept_from = aliased(Order)
    ended_at = select(sa.func.max(OrderTransitionHistory.created_at)).where(
        OrderTransitionHistory.order_id == kept_from.id, OrderTransitionHistory.to_value.in_([status.value for status in ENDED]),
    ).correlate(kept_from).scalar_subquery()
    sent: dict[UUID, list[sa.Row]] = defaultdict(list)
    for row in await db.execute(select(
        AdvertiserPayment.advertiser_id, AdvertiserPayment.amount, AdvertiserPayment.order_ids, OF_ORDER.label("kept_of"),
        sa.func.greatest(AdvertiserPayment.confirmed_at, ended_at).label("since"),
    ).outerjoin(kept_from, kept_from.id == OF_ORDER).where(
        AdvertiserPayment.advertiser_id.in_(who), AdvertiserPayment.status != AdvertiserPaymentStatus.CANCELLED.value,
        sa.or_(AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value, *([AdvertiserPayment.sent_at.is_not(None)] if sent_counts else [])),
        sa.or_(OF_ORDER.is_(None), kept_from.status.in_(ENDED)),
    )):
        sent[row.advertiser_id].append(row)
    rates = await tier_rates(db)
    done_at = sa.func.coalesce(Order.completed_at, Order.created_at)
    orders: dict[UUID, dict[str, sa.Row]] = defaultdict(dict)
    for order in await db.execute(
        select(
            Order.advertiser_id, Order.id, Order.order_number, Order.status, Order.total_gold, Order.gold_paid, Order.advertiser_commission_rate_bp,
            Order.commission_rate_at_completion, done_at.label("done_at"),
        ).where(Order.advertiser_id.in_(who), Order.status == OrderStatus.COMPLETED).order_by(done_at, Order.id)
    ):
        orders[order.advertiser_id][str(order.id)] = order
    return {one.id: _what_waits(sent[one.id], orders[one.id], rates[AdvertiserTier(one.advertiser_tier)]) for one in advertisers}


def _what_waits(sent: list[sa.Row], orders: dict[str, sa.Row], current_rate_bp: int) -> list[tuple[sa.Row | PaidBack, int]]:
    """Of one advertiser: the gold that was sent to them, or that they kept, shared out among their completed orders, the oldest first."""
    commission = {one: order_commission(order, current_rate_bp) for one, order in orders.items()}
    left = dict(commission)

    def take(gold: int, some: Iterable[str]) -> int:
        """The gold is of these orders. Returns what is over."""
        for one in some:
            part = min(gold, left[one])
            left[one] -= part
            gold -= part
        return gold

    over, kept = 0, Counter()
    for row in sent:
        gold = row.amount
        if row.kept_of:
            kept[str(row.kept_of)] += gold
            continue
        named = set(json.loads(row.order_ids)) if row.order_ids else set()
        over += take(gold, [one for one in orders if one in named]) if gold > 0 else gold
    for one, gold in kept.items():
        over += take(gold, [one] if one in orders else []) if gold > 0 else gold
    if over > 0:
        take(over, orders)
    for one in reversed(orders):
        if over >= 0:
            break
        again = min(-over, commission[one] - left[one])
        left[one] += again
        over += again
    waiting = [(order, left[one]) for one, order in orders.items() if left[one] > 0]
    if over < 0:
        waiting.append((PaidBack(max(row.since for row in sent if row.amount < 0)), -over))
    return waiting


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
            f"The boosters get {format_rate_display(boosters)} of the price and an affiliate up to {format_rate_display(HIGHEST_AFFILIATE_RATE_BP)}, so "
            f"each of the two can get {format_rate_display((left + 2 * rate_bp) // 2)} at most: with {format_rate_display(rate_bp)} the platform would "
            f"lose {format_rate_display(-left)} of the order"
        )


def most_of_a_milestone(orders: int, others: Iterable[tuple[int, int]]) -> int:
    """The most gold that a milestone can give, with the orders that it asks for: what the smallest ones that count leave to the platform, once
    the boosters and the highest affiliate have their parts. `others`: what each of the other milestones asks for and gives. They count the
    same orders, so all of them together give no more than that, neither with this one nor with a later one."""
    others = list(others)
    each = calculate_commission(SMALLEST_THAT_COUNTS, max(0, platform_rate_bp(HIGHEST_AFFILIATE_RATE_BP)))
    reached = {orders, *(asks for asks, _ in others if asks > orders)}
    return max(0, min(asks * each - sum(gold for before, gold in others if before <= asks) for asks in reached))


def refuse_milestone_at_a_loss(orders: int, gold: int, others: Iterable[tuple[int, int]]) -> None:
    """Raise ValueError if the reward of a milestone is more than what its orders leave to the platform (most_of_a_milestone)."""
    others = list(others)
    if gold > (most := most_of_a_milestone(orders, others)):
        alone = most_of_a_milestone(orders, [])
        leave = f"Its {counted(orders, 'order leaves', 'orders leave')} the platform {alone:,}g at least"
        raise ValueError(
            f"{leave}{', and the other milestones give a part of it' if most < alone else ''}, so it can give {most:,}g at most: with {gold:,}g it "
            "would lose gold"
        )


def format_rate_display(rate_bp: int) -> str:
    """A rate, which is saved in hundredths of 1%: "25%" for 2500."""
    return percent(rate_bp / 100)
