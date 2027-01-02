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
from app.models.order import Order, OrderStatus, OrderTransitionHistory, TransitionType
from app.models.raid import RaidRun, RaidSeat
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.services.collected_orders import collected_by
from app.services.raid_pay import Parts, parts_of
from app.services.state_machine import first_started_at


@dataclass
class _Back:
    """What went back of an order, or has to."""
    gold: int = 0  # that its disputes decided
    balance: int = 0
    since: datetime | None = None  # when the first of those disputes was opened
    decided: list[tuple[datetime, int]] = field(default_factory=list)  # when each one was solved, with its gold
    refunds: list[tuple[datetime, int]] = field(default_factory=list)
    in_the_ledger: bool = False  # somebody wrote down gold of it

    def given(self, since: datetime | None) -> int:
        """The gold that an admin wrote down as given since a dispute was opened: it is what a dispute decides."""
        first = min(filter(None, (self.since, since)), default=None)
        return sum(gold for at, gold in self.refunds if first and at >= first)

    def waits(self) -> tuple[int, datetime | None]:
        """The gold that nobody has written down as given, and since when: what was given is of the disputes that were solved first."""
        left = -self.given(None)
        for at, gold in sorted(self.decided):
            left += gold
            if left > 0:
                return self.gold - self.given(None), at
        return 0, None


async def _back_of(db: AsyncSession, order_ids: Iterable[UUID]) -> dict[UUID, _Back]:
    ids, back = set(order_ids), defaultdict(_Back)
    if not ids:
        return back
    for order_id, amount, balance, opened, solved in await db.execute(
        select(Dispute.order_id, Dispute.refund_amount, Dispute.refund_balance, Dispute.created_at, Dispute.resolved_at)
        .where(Dispute.order_id.in_(ids), Dispute.refund_amount > 0).order_by(Dispute.created_at)
    ):
        one = back[order_id]
        one.gold, one.balance, one.since = one.gold + amount - (balance or 0), one.balance + (balance or 0), one.since or opened
        one.decided.append((solved or opened, amount - (balance or 0)))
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


def _is_recorded(order: Order, back: _Back) -> bool:
    """Did an admin write its gold down, also if it went back since? One can be confirmed without that."""
    return bool(order.gold_paid or back.in_the_ledger)


def _gold_that_arrived(order: Order, back: _Back) -> int:
    """What its customer paid of its gold, and is in the order. An admin can confirm an order without writing its gold down: then it is its price.
    Not of one that waits for its payment, also if it waits for it again: there it is only what is written down."""
    if order.status == OrderStatus.PENDING or _is_recorded(order, back):
        return order.gold_paid or 0
    return order.total_gold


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
        paid = _gold_that_arrived(order, went) + went.given(dispute.created_at)
        left[dispute.id] = Parts(max(0, paid - went.gold), *_balance_left(order, went.balance))
    return left


def _no_gold_is_left(order: Order, back: _Back) -> bool:
    return _gold_that_arrived(order, back) <= max(0, back.gold - back.given(None))


async def all_went_back(db: AsyncSession, order: Order) -> bool:
    """Is nothing left of what the customer paid, once what its disputes decided is given and with what an admin wrote down as given? Then
    nobody earns for having brought them."""
    if order.raid_run_id:
        return not order.booster_pay_base  # its price goes down with what goes back
    back = (await _back_of(db, [order.id]))[order.id]
    if not (back.gold or back.balance or back.refunds):
        return False
    return _no_gold_is_left(order, back) and not sum(_balance_left(order, back.balance))


async def all_its_gold_went_back(db: AsyncSession, order: Order) -> bool:
    """The same of its gold alone, whatever is left of a balance that paid a part: for what is a part of the gold. One that only a balance paid
    has no gold, so it is all of it."""
    if order.raid_run_id:
        if order.gold_paid and not order.total_gold:  # its price went down with what goes back, and that gold is in it until its receipt
            return True
    else:
        back = (await _back_of(db, [order.id]))[order.id]
        if (back.gold or back.refunds) and _no_gold_is_left(order, back):
            return True
    return await all_went_back(db, order)


async def nobody_does_it(db: AsyncSession, *orders: Order) -> set[UUID]:
    """Which of these orders are paid and wait: in the queue, in their roll, or for a booster or a team that has not begun. The ones that have to
    be cancelled to give everything back, or somebody would play them for nothing and be paid. One that was begun and sent back is only one of
    them while it has no booster. A seat is played with its run."""
    waits = [order for order in orders if order.takes_a_booster and order.status in (OrderStatus.CONFIRMED, OrderStatus.ROLLING)]
    begun = set(await db.scalars(
        select(Order.id).where(Order.id.in_([order.id for order in waits]), first_started_at().is_not(None))
    )) if waits else set()
    return {order.id for order in waits if not order.booster_id or order.id not in begun}


def pays_with_balance_still(order: Order) -> bool:
    """It waits for its payment, and what it used of a balance pays a part of it while it is open: that goes back by cancelling it, and not with a
    dispute. The price of a seat goes down with what goes back."""
    return order.status == OrderStatus.PENDING and not order.raid_run_id


async def not_recorded(db: AsyncSession, *orders: Order) -> set[UUID]:
    """Which of these orders are paid, or were when they were cancelled, and nobody wrote their gold down. No gold goes back of one that is
    cancelled until somebody does, in it."""
    asked = [order for order in orders if order.total_gold and not order.gold_paid]
    back = await _back_of(db, (order.id for order in asked))
    asked = [order for order in asked if not _is_recorded(order, back[order.id])]
    over = [order.id for order in asked if order.status == OrderStatus.CANCELLED]
    were_paid = set(await db.scalars(select(OrderTransitionHistory.order_id).where(
        OrderTransitionHistory.order_id.in_(over), OrderTransitionHistory.transition_type == TransitionType.STATUS,
        OrderTransitionHistory.to_value == OrderStatus.CANCELLED.value, OrderTransitionHistory.from_value != OrderStatus.PENDING.value,
    ))) if over else set()
    return {order.id for order in asked if order.id not in over or order.id in were_paid}


async def cancel_it_instead(db: AsyncSession, order: Order) -> str:
    """What gives everything back of an order that nobody does, for whoever reads it in place of that."""
    if await not_recorded(db, order):
        return (
            f"Nobody is doing {order.order_number} now, and its gold is not written down: cancel it, and then an admin with Manage Payments records "
            f"its {order.total_gold:,}g in it, to give it back with a refund code."
        )
    return f"Nobody is doing {order.order_number} now: cancel it, and everything that its customer paid goes back with that."


async def gold_that_waits(db: AsyncSession, *orders: Order) -> dict[UUID, tuple[int, datetime]]:
    """The gold that the disputes of each of these orders gave back, that is still in it and that nobody has written down as given
    (refunds_to_give.py lists it), and since when. Not of a seat nor of a cancelled order, which have a receipt (Order.refund)."""
    back = await _back_of(db, (order.id for order in orders if not order.raid_run_id and order.status != OrderStatus.CANCELLED))
    waits = {order: back[order.id].waits() for order in orders if order.id in back}
    return {order.id: (min(gold, order.gold_paid), since) for order, (gold, since) in waits.items() if gold and order.gold_paid}


async def gold_without_its_order(db: AsyncSession, *orders: Order) -> dict[UUID, tuple[int, datetime]]:
    """The same of the orders whose gold nobody wrote down, which are paid all the same: it is written down first, and then this is given. Of one
    that was cancelled after its dispute, all of it is. Not while its advertiser has it: then it waits for them."""
    asked = {order.id: order for order in orders if not (order.raid_run_id or order.status == OrderStatus.PENDING or order.gold_with_advertiser)}
    unwritten = await not_recorded(db, *asked.values())
    waits = {order_id: back.waits() for order_id, back in (await _back_of(db, unwritten)).items()} if unwritten else {}
    return {order_id: (asked[order_id].total_gold if asked[order_id].status == OrderStatus.CANCELLED else gold, since)
            for order_id, (gold, since) in waits.items() if gold}


async def gold_to_give(db: AsyncSession, *orders: Order) -> dict[UUID, int]:
    """How much it is, without since when."""
    return {order_id: gold for order_id, (gold, _) in (await gold_that_waits(db, *orders)).items()}


async def told_by_its_disputes(db: AsyncSession, order: Order) -> int:
    """The gold that the disputes of an order gave back and that nobody has given: who pays heard of it when each one was solved, also if the
    order is cancelled now."""
    return (await _back_of(db, [order.id]))[order.id].waits()[0]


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
    is_cancelled = dispute.order.status == OrderStatus.CANCELLED
    if not sum(left) and is_cancelled and dispute.order.gold_with_advertiser:
        who = (await collected_by(db, [dispute.order]))[dispute.order_id]
        raise ValueError(
            f"{who.name} still has {who.has:,}g of {dispute.order.order_number}: once an admin with Manage Payments writes down in Gold With "
            "Advertisers that it was handed over, it goes back with a refund code. Then solve the dispute."
        )
    if not sum(left) and is_cancelled and await not_recorded(db, dispute.order):
        raise ValueError(
            f"The gold of {dispute.order.order_number} is not written down: an admin with Manage Payments records it in the order, to give it back "
            "with a refund code. Then solve the dispute."
        )
    if amount is None and not sum(left):
        raise ValueError("Nothing is left to give back of this order. Choose another answer, or write 0 as the refund")
    if amount is not None and amount > sum(left):
        raise ValueError(
            f"Only {sum(left):,}g can go back: {left.gold:,}g of gold and {left.loyalty + left.affiliate:,}g of balance. The rest was not "
            "paid, or went back already"
        )
    amount = sum(left) if amount is None else amount
    if amount and amount == sum(left) and await nobody_does_it(db, dispute.order):
        raise ValueError(f"{await cancel_it_instead(db, dispute.order)} Then solve the dispute.")
    parts = parts_of(amount, **left._asdict())
    if pays_with_balance_still(dispute.order) and parts.loyalty + parts.affiliate:
        raise ValueError(
            f"{dispute.order.order_number} waits for its payment: cancel it, and the balance that it used goes back with that. Then solve the dispute.")
    return amount, parts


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
