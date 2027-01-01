"""The gold that goes back to the customers and that nobody has given yet, or whose receipt has not come: one list for the page of the admins of
the payments (Transactions), for what it says that is not of the platform, and for the reminder of each day (owed_gold.py).

What each order gives back is worked out where its rule is: all of a cancelled one and a part of a seat in Order.gold_to_give_back, and what
the disputes of any other gave back in dispute_refunds.gold_that_waits, or in gold_without_its_order if nobody wrote its gold down. A seat whose run
is not closed gives back what a dispute decided, once it is.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.operations import Dispute
from app.models.order import Order, OrderStatus, OrderTransitionHistory
from app.models.raid import NOT_CLOSED, RaidSeat
from app.models.transaction import Transaction, TransactionType
from app.services.dispute_refunds import gold_that_waits, gold_without_its_order

# How it is given: with a code that its customer confirms, written down by hand, in Advertiser Payouts because its advertiser collected the
# order, not until its raid run is closed, or not until somebody writes down the gold of its order
How = Literal["receipt", "by_hand", "advertiser", "after_run", "unwritten"]


def refund_page(what: str) -> str:
    """The list, with the refund of this order, or with the ones of a raid run, by their number."""
    return f"/admin/payments/transactions?refund={what}"


@dataclass
class GoldBack:
    """What waits of one order. It comes with its customer, its advertiser and its service."""
    order: Order
    gold: int
    since: datetime
    how: How


def _last(what, *which):
    return select(func.max(what.created_at)).where(what.order_id == Order.id, *which).correlate(Order).scalar_subquery()


async def to_give_back(db: AsyncSession) -> list[GoldBack]:
    """All of it, whoever has waited most first.

    They wait since the order was cancelled or its run was closed, or since the last of their gold reached an admin. What a dispute decides
    waits since then, and what is written down by hand since the oldest dispute that is not given yet."""
    decided = select(func.max(Dispute.resolved_at)).where(Dispute.order_id == Order.id, Dispute.refund_amount > 0).correlate(Order).scalar_subquery()
    over = _last(OrderTransitionHistory, OrderTransitionHistory.to_value.in_((OrderStatus.CANCELLED.value, OrderStatus.COMPLETED.value)))
    arrived = _last(Transaction, Transaction.type == TransactionType.PAYMENT)
    after_run = select(RaidSeat.to_return).where(RaidSeat.order_id == Order.id).correlate(Order).scalar_subquery()
    is_cancelled = Order.status == OrderStatus.CANCELLED
    is_a_part = and_(Order.status == OrderStatus.COMPLETED, Order.raid_run_id.is_not(None), Order.gold_paid > Order.total_gold)
    since = case((is_cancelled, func.greatest(over, arrived)), (is_a_part, func.greatest(decided, over, arrived)), else_=decided)
    rows = (await db.execute(
        select(Order, func.coalesce(since, Order.created_at), after_run)
        .options(selectinload(Order.customer), selectinload(Order.advertiser), selectinload(Order.service))
        .where(or_(
            and_(Order.gold_paid > 0, or_(
                is_cancelled, is_a_part, and_(Order.status.in_(NOT_CLOSED), Order.raid_run_id.is_not(None), after_run > 0))),
            and_(Order.takes_a_booster, select(Dispute.id).where(Dispute.order_id == Order.id, Dispute.refund_amount > 0).correlate(Order).exists()),
        ))
    )).all()
    orders = [order for order, *_ in rows]
    by_hand, unwritten = await gold_that_waits(db, *orders), await gold_without_its_order(db, *orders)
    found = []
    for order, at, later in rows:
        if order.gold_to_give_back:
            found.append(GoldBack(order, order.gold_to_give_back, at, "advertiser" if order.was_collected else "receipt"))
        elif order.raid_run_id:
            found.append(GoldBack(order, min(later or 0, order.gold_paid), at, "after_run"))
        elif order.id in by_hand:
            found.append(GoldBack(order, *by_hand[order.id], "by_hand"))
        elif order.id in unwritten:
            found.append(GoldBack(order, *unwritten[order.id], "unwritten"))
    return sorted(found, key=lambda one: (one.since, one.order.order_number))


async def owed_refunds(db: AsyncSession) -> int:
    """What the platform has and is of the customers, as far as it is written down."""
    return sum(one.gold for one in await to_give_back(db) if one.how != "unwritten")
