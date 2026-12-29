"""What the boosters are owed and what is reserved for them, shared by admin reads and writes, and by the bot."""
import json
from typing import Iterable
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.booster_payment import BoosterPayment, PaymentStatus, _utc_now_naive
from app.models.order import Order, OrderBooster, OrderBoosterStatus, OrderStatus
from app.models.order import PaymentStatus as SharePaymentStatus
from app.models.transaction import Transaction, TransactionType
from app.services.assembly_service import estimated_share


# What Booster Pays owes: the share that was saved for each booster who finished an order, until they confirm it.
OWED = (
    Order.status == OrderStatus.COMPLETED,
    OrderBooster.status == OrderBoosterStatus.COMPLETED,
    OrderBooster.payment_status == SharePaymentStatus.UNPAID,
    OrderBooster.payout_amount > 0,
)


def payout_order_ids(payment: BoosterPayment) -> list[UUID]:
    if payment.order_ids is None:
        return []  # From before a payout had to name its orders.
    try:
        values = json.loads(payment.order_ids)
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError
        return [UUID(value) for value in values]
    except (ValueError, TypeError):
        raise HTTPException(409, "Invalid payment allocation. Review the payout record before continuing.")


def open_payout_filter():
    # Expiry releases an unsent draft. Gold marked sent still needs a receipt,
    # even if a background task has already expired the confirmation code.
    return or_(
        and_(BoosterPayment.status == PaymentStatus.PENDING, BoosterPayment.expires_at >= _utc_now_naive()),
        BoosterPayment.status == PaymentStatus.AWAITING_CONFIRMATION,
        and_(BoosterPayment.status == PaymentStatus.EXPIRED, BoosterPayment.sent_at.isnot(None)),
    )


async def open_payouts(db: AsyncSession, booster_id: UUID | None = None) -> list[BoosterPayment]:
    query = select(BoosterPayment).where(open_payout_filter())
    if booster_id is not None:
        query = query.where(BoosterPayment.booster_id == booster_id)
    else:
        query = query.options(selectinload(BoosterPayment.admin), selectinload(BoosterPayment.booster))
    return list((await db.scalars(query.order_by(BoosterPayment.created_at.desc()))).all())


def reservations(payments: list[BoosterPayment]) -> dict[tuple[UUID, UUID], BoosterPayment]:
    return {
        (payment.booster_id, order_id): payment
        for payment in payments for order_id in payout_order_ids(payment)
    }


async def paid_orders(db: AsyncSession, order_ids: Iterable[UUID]) -> set[UUID]:
    """Which of these completed orders have every payout confirmed, or none to make: a sale can take the whole price off, and the
    share of a very small one is nothing.

    One that costs gold and has no places is not, because nobody confirmed anything, until the admins have written down that
    they paid all of it by hand.
    """
    order_ids = list(order_ids)
    price = Order.total_gold + Order.affiliate_balance_used + Order.loyalty_balance_used  # Order.booster_pay_base
    free = await db.scalars(select(Order.id).where(Order.id.in_(order_ids), price == 0))
    rows = (await db.execute(
        select(OrderBooster.order_id, OrderBooster.payment_status, OrderBooster.payout_amount).where(
            OrderBooster.order_id.in_(order_ids),
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.payout_amount.isnot(None),
        )
    )).all()
    by_hand = await db.scalars(
        select(Order.id).join(Transaction, Transaction.order_id == Order.id)
        .where(
            Order.id.in_(order_ids), Transaction.type == TransactionType.PAYOUT,
            ~select(OrderBooster.id).where(OrderBooster.order_id == Order.id).exists(),
        )
        .group_by(Order.id)
        .having(func.sum(Transaction.gold_amount) >= estimated_share(price) * func.greatest(Order.required_boosters, 1))
    )
    return {order_id for order_id, *_ in rows}.union(free, by_hand) - {
        order_id for order_id, status, amount in rows if status != SharePaymentStatus.PAID and amount
    }


async def owed_places(db: AsyncSession, open_now: list[BoosterPayment], *only) -> list[OrderBooster]:
    """The places that are owed and not reserved, each one with its order and its booster.

    `open_now` is what open_payouts gave, asked before: a payout that is confirmed between the two reads was
    reserved in the first one and is paid in this one. The other way round it would be owed again.
    """
    reserved = reservations(open_now)
    places = await db.scalars(
        select(OrderBooster).join(Order, Order.id == OrderBooster.order_id).where(*OWED, *only)
        .options(selectinload(OrderBooster.booster), selectinload(OrderBooster.order))
        .order_by(OrderBooster.completed_at, OrderBooster.id)
    )
    return [place for place in places if (place.booster_id, place.order_id) not in reserved]


async def payouts_to_send(db: AsyncSession, numbers: list[str]) -> dict:
    """What to send for these orders, and what is left out and why: nobody is forgotten nor paid twice.

    It reserves nothing. Until an admin opens the payouts in Booster Pays, it gives the same again.
    """
    numbers = list(dict.fromkeys(number.strip().upper() for number in numbers))
    orders = {order.order_number: order for order in await db.scalars(
        select(Order).where(Order.order_number.in_(numbers))
        .options(selectinload(Order.order_boosters).selectinload(OrderBooster.booster))
    )}
    open_now = await open_payouts(db)
    reserved = reservations(open_now)
    due = {place.id for place in await owed_places(db, open_now, Order.order_number.in_(numbers))}

    payouts, left_out = [], []

    def leave(number: str, reason: str, boosters: Iterable[str] = ()) -> None:
        left_out.append({"order_number": number, "reason": reason, "boosters": list(boosters)})

    for number in numbers:
        order = orders.get(number)
        if not order or order.status != OrderStatus.COMPLETED:
            leave(number, "not found" if not order else "cancelled" if order.status == OrderStatus.CANCELLED
                  else "not completed yet")
            continue
        places = [place for place in order.order_boosters if place.status == OrderBoosterStatus.COMPLETED]
        if not places:
            # With any place at all, guard_manual_payout refuses to pay it by hand
            leave(number, "already paid by hand" if await payout_recorded(db, order.id)
                  else "nobody has a share of it in Booster Pays" if order.order_boosters
                  else "not in Booster Pays: pay it by hand")
        why: dict[str, list[str]] = {}
        for place in places:
            payment = reserved.get((place.booster_id, order.id))
            if place.id in due:
                payouts.append({
                    "order_number": number, "discord_id": place.booster.discord_id,
                    "discord_username": place.booster.discord_username, "amount": place.payout_amount,
                })
                continue
            if payment:
                reason = "sent, and not confirmed yet" if payment.sent_at else "their payout is open in Booster Pays"
            else:
                reason = (
                    "no share saved in Booster Pays" if place.payout_amount is None
                    else "already paid" if place.payout_amount else "its share is 0g"
                )
            why.setdefault(reason, []).append(place.booster.discord_username)
        for reason, boosters in why.items():
            leave(number, reason, boosters)

    to_send = {payout["order_number"] for payout in payouts}
    return {
        "orders": [
            {"order_number": number, "total_gold": orders[number].total_gold} for number in numbers if number in to_send
        ],
        "payouts": payouts,
        "left_out": left_out,
    }


async def guard_manual_payout(db: AsyncSession, order_id: UUID) -> None:
    # Preserve manual reconciliation for legacy orders without participation rows.
    if await db.scalar(select(OrderBooster.id).where(OrderBooster.order_id == order_id).limit(1)):
        raise HTTPException(409, "Use Booster Pays. Only the recipient can confirm this payout.")


async def payout_recorded(db: AsyncSession, order_id: UUID) -> bool:
    """Has a payout been recorded for this order? Before it is completed, only one made by hand can be."""
    return bool(await db.scalar(
        select(Transaction.id)
        .where(Transaction.order_id == order_id, Transaction.type == TransactionType.PAYOUT)
        .limit(1)
    ))


async def refuse_if_paid(db: AsyncSession, order_id: UUID) -> None:
    """A new booster would be paid for an order that somebody was paid for already."""
    if await payout_recorded(db, order_id):
        raise HTTPException(409, "This order already has a payout recorded. Its booster cannot change.")
