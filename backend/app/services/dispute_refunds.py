"""What a dispute gives back of an order: gold first, then the milestone balance and then the one of an affiliate (raid_pay.parts_of).

The balance is of its customer again at once. The gold is given to them in the game by an admin, who writes it down in the order as a
refund, before the dispute is solved or after it. The price of the order stays, and what it used of each balance too: what its boosters and
its advertiser earn is worked out with them, and a dispute does not change that. So what went back already is read from the disputes and
from the ledger of the order.

A seat of a raid run says it by itself: what a dispute decides goes back when its run is closed, and its price goes down with that
(raid_seats.decide_return).
"""
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import Dispute
from app.models.order import Order, OrderStatus
from app.models.raid import RaidRun, RaidSeat
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.services.raid_pay import Parts, parts_of


@dataclass
class _Back:
    """What went back of an order, or has to."""
    gold: int = 0  # that its disputes decided
    balance: int = 0
    since: datetime | None = None  # when the first of those disputes was opened
    refunds: list[tuple[datetime, int]] = field(default_factory=list)
    in_the_ledger: bool = False  # somebody wrote down gold of it

    def given(self, since: datetime | None) -> int:
        """The gold that an admin wrote down as given since a dispute was opened: it is what a dispute decides."""
        first = min(filter(None, (self.since, since)), default=None)
        return sum(gold for at, gold in self.refunds if first and at >= first)


async def _back_of(db: AsyncSession, order_ids: Iterable[UUID]) -> dict[UUID, _Back]:
    ids, back = set(order_ids), defaultdict(_Back)
    if not ids:
        return back
    for order_id, amount, balance, opened in await db.execute(
        select(Dispute.order_id, Dispute.refund_amount, Dispute.refund_balance, Dispute.created_at)
        .where(Dispute.order_id.in_(ids), Dispute.refund_amount > 0).order_by(Dispute.created_at)
    ):
        one = back[order_id]
        one.gold, one.balance, one.since = one.gold + amount - (balance or 0), one.balance + (balance or 0), one.since or opened
    for order_id, kind, gold, at in await db.execute(
        select(Transaction.order_id, Transaction.type, Transaction.gold_amount, Transaction.created_at)
        .where(Transaction.order_id.in_(ids), Transaction.type != TransactionType.PAYOUT)
    ):
        back[order_id].in_the_ledger = True
        if kind == TransactionType.REFUND:
            back[order_id].refunds.append((at, gold))
    return back


def _balance_left(order: Order, balance: int) -> tuple[int, int]:
    """Of the milestones and of an affiliate, once `balance` went back."""
    loyalty = order.loyalty_balance_used or 0
    return max(0, loyalty - balance), max(0, (order.affiliate_balance_used or 0) - max(0, balance - loyalty))


def _less(all_of_it: Parts, went: Parts) -> Parts:
    return Parts(*(had - gone for had, gone in zip(all_of_it, went)))


async def left_of(db: AsyncSession, *disputes: Dispute) -> dict[UUID, Parts]:
    """What each of these disputes can give back, by what paid its order. Each one comes with it."""
    back, left = await _back_of(db, (one.order_id for one in disputes if not one.order.raid_run_id)), {}
    seats = [one.order_id for one in disputes if one.order.raid_run_id]
    decided = {order_id: gold for order_id, gold in await db.execute(
        select(RaidSeat.order_id, RaidSeat.to_return).where(RaidSeat.order_id.in_(seats))
    )} if seats else {}
    for dispute in disputes:
        order, went = dispute.order, back[dispute.order_id]
        if order.status == OrderStatus.CANCELLED:  # all of it goes back with that, and its balance did already
            left[dispute.id] = Parts(order.gold_paid or 0, 0, 0)
            continue
        if order.raid_run_id:
            price = Parts(order.total_gold, order.loyalty_balance_used or 0, order.affiliate_balance_used or 0)
            # What was decided before its run is closed waits for that. After it, the price is what is left
            waits = 0 if order.status == OrderStatus.COMPLETED else decided.get(order.id) or 0
            left[dispute.id] = _less(price, parts_of(waits, **price._asdict()))
            continue
        # An admin can confirm an order without writing its gold down: then its price is what was paid
        paid = (order.gold_paid or 0) + went.given(dispute.created_at) if order.gold_paid or went.in_the_ledger else order.total_gold
        left[dispute.id] = Parts(max(0, paid - went.gold), *_balance_left(order, went.balance))
    return left


async def gold_to_give(db: AsyncSession, *orders: Order) -> dict[UUID, int]:
    """The gold that the disputes of each of these orders gave back, that is still in it and that nobody has written down as given
    (order_service.owed_refunds adds it up). Not of a seat nor of a cancelled order, which have a receipt (Order.refund)."""
    back = await _back_of(db, (order.id for order in orders if not order.raid_run_id and order.status != OrderStatus.CANCELLED))
    return {
        order.id: gold for order in orders if order.id in back
        and (gold := min(max(0, back[order.id].gold - back[order.id].given(None)), order.gold_paid or 0))
    }


async def given_back(db: AsyncSession, *orders: Order) -> dict[UUID, int]:
    """The gold of each of these orders that its customer has again, as the ledger says it: of a cancelled one, of a seat or by a dispute. Not
    what they paid again after that. The gold that arrives for an order that is over is no payment of it: it goes back too."""
    back, is_over = Counter(), {order.id for order in orders if order.status == OrderStatus.CANCELLED or (
        order.raid_run_id and order.status == OrderStatus.COMPLETED)}
    for order_id, kind, gold in await db.execute(
        select(Transaction.order_id, Transaction.type, Transaction.gold_amount)
        .where(Transaction.order_id.in_([order.id for order in orders]), Transaction.type != TransactionType.PAYOUT).order_by(Transaction.created_at)
    ) if orders else ():
        if kind == TransactionType.REFUND:
            back[order_id] += gold
        elif order_id not in is_over:
            back[order_id] = max(0, back[order_id] - gold)
    return back


async def given_before(db: AsyncSession, dispute: Dispute, gold: int) -> int:
    """How much of the gold of a dispute that has just been solved its customer has already: what was given and is of no other dispute."""
    back = (await _back_of(db, [dispute.order_id]))[dispute.order_id]
    return min(gold, max(0, back.given(None) - (back.gold - gold)))


async def balance_left(db: AsyncSession, order: Order) -> tuple[int, int]:
    """The milestone balance and the one of an affiliate that a cancellation gives back: what a dispute gave back does not come twice. A seat
    says it by itself."""
    went = 0 if order.raid_run_id else (await _back_of(db, [order.id]))[order.id].balance
    return _balance_left(order, went)


async def split(db: AsyncSession, dispute: Dispute, amount: int | None) -> tuple[int, Parts]:
    """How much a dispute gives back, and with what. None: all that is left. Raises ValueError if there is not as much. Its order is locked,
    and its run too: whoever closes it writes what goes back of each seat."""
    if dispute.order.raid_run_id:
        await db.execute(select(RaidRun.id).where(RaidRun.id == dispute.order.raid_run_id).with_for_update())
    left = (await left_of(db, dispute))[dispute.id]
    if amount is None and not sum(left):
        raise ValueError("Nothing is left to give back of this order. Choose another answer, or write 0 as the refund")
    if amount is not None and amount > sum(left):
        raise ValueError(
            f"Only {sum(left):,}g can go back: {left.gold:,}g of gold and {left.loyalty + left.affiliate:,}g of balance. The rest was not "
            "paid, or went back already"
        )
    amount = sum(left) if amount is None else amount
    return amount, parts_of(amount, **left._asdict())


async def say_what_was_balance(db: AsyncSession, order: Order, back: Parts) -> None:
    """The run of a seat is closed, and this went back of it: how much was balance of what each of its disputes had decided before, gold first.
    It can be less than they decided, if the admin who closed it wrote another amount."""
    for dispute in await db.scalars(
        select(Dispute).where(Dispute.order_id == order.id, Dispute.refund_amount > 0, Dispute.refund_balance.is_(None)).order_by(Dispute.resolved_at)
    ):
        parts = parts_of(dispute.refund_amount, **back._asdict())
        dispute.refund_balance = parts.loyalty + parts.affiliate
        back = _less(back, parts)


async def give_balance(db: AsyncSession, order: Order, dispute: Dispute, admin: User) -> Parts | None:
    """What a dispute that was solved now gives back. Its balance is of its customer again. None: it gives nothing back. The order is
    locked, and whoever calls this commits."""
    from app.routers.orders._settlement import give_balance_back  # it imports what imports this module

    parts = dispute.goes_back
    if not parts or not sum(parts):
        return None
    await give_balance_back(db, order, admin, None, affiliate=parts.affiliate, loyalty=parts.loyalty)
    return parts
