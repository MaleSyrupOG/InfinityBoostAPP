"""An advertiser collects the gold of their customer, and hands it over to an admin less their commission.

The customer pays a character of the advertiser (Order.pay_to), and the order waits. What the two of them say of that gold is only
a mark (Order.gold_with_advertiser): it goes in the ledger when an admin has it. When all but the commission has arrived, what is
missing is what the advertiser kept. It is written down as paid, and as a payout that they have already, so what is true of the
gold of any order is true of these. What they owe is not saved: it is the same sum as what they are owed, below zero.

The rules and the examples are in docs/superpowers/specs/2026-12-29-cobro-del-anunciante-design.md, and who hears what in
collected_notices.py. The caller of what changes an order has locked it, and commits.
"""
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Literal, Sequence
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditAction
from app.models.gold_receiver import OF_THE_PLATFORM, GoldReceiver, first_on
from app.models.order import (
    ActorType, Faction, HandOverState, Order, OrderStatus, OrderTransitionHistory, Region, _utc_now_naive,
)
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS, has_permission, refuse_gold_of_ones_own
from app.schemas.order import CollectedBy, HandOver, HandOverSummary, PayTo
from app.schemas.transaction import GivenBy
from app.services.audit_service import log_order_event
from app.services.auth import has_role
from app.services.commission_service import calculate_commission, debts, format_rate_display, kept_of, order_commission
from app.services.gold_receivers import place, show_one
from app.services.payment_confirmation import confirm_if_paid, write_down_late_gold
from app.services.payment_deadline import refuse_without_price, restart_period
from app.services.roll_service import reset_round
from app.services.state_machine import execute_status_transition
from app.wording import counted, time_mark

logger = logging.getLogger(__name__)

# The page of the payouts of the advertisers, and the place in it where the admins of the payments write this gold down
ADVERTISER_PAYS = "/admin/payments/advertiser"
HAND_OVERS = f"{ADVERTISER_PAYS}#gold-with-advertisers"

# How long an advertiser has to hand over the gold. It is also how long anybody waits before the admins are reminded (owed_gold.py).
LATE = timedelta(hours=24)

# The notes of a payment that never reached an admin, in the ledger and in the payout of the advertiser.
KEPT = "Kept by its advertiser as their commission"
NOT_HANDED_OVER = "Not handed over by its advertiser"

LOAD_AGAIN = (
    "Say who gave you this gold: its customer or its advertiser. If you do not see that question, load the page again."
)

State = HandOverState


def named(who: PayTo | None) -> str | None:
    return who and f"{who.character}-{who.realm}"


# ------------------------------------------------------------------------------------------------ who may collect


def why_they_cannot_collect(user: User) -> str | None:
    """Why an admin cannot let this account collect, or None."""
    name = user.discord_username
    if not has_role(user, "advertiser"):
        return f"{name} is not an advertiser. The role is given in Users."
    if user.is_banned:
        return f"The account of {name} is suspended."
    if has_permission(user, MANAGE_PAYMENTS):  # nobody hands gold over to themselves
        return f"{name} manages the payments, so they receive gold for the platform already."
    return None


def is_late(order: Order) -> bool:
    """The rule of late_order, for one that was read."""
    since, said = order.payment_submitted_at, order.handed_over_at
    return order.gold_with_advertiser and since < _utc_now_naive() - LATE and (said is None or said > since + LATE)


async def late_order(db: AsyncSession, advertiser_id: UUID) -> Order | None:
    """The first order whose gold they have had for more than a day without saying in time that they handed it over. Saying it after that
    changes nothing: they are late until an admin writes it down."""
    return await db.scalar(
        select(Order).where(
            Order.advertiser_id == advertiser_id, Order.gold_with_advertiser, Order.payment_submitted_at < _utc_now_naive() - LATE,
            or_(Order.handed_over_at.is_(None), Order.handed_over_at > Order.payment_submitted_at + LATE),
        ).order_by(Order.payment_submitted_at).limit(1)
    )


async def collecting_character(db: AsyncSession, advertiser: User | None, region: Region, faction: Faction) -> str | None:
    """The one that the customers of this advertiser are told to pay there. None: they may not collect."""
    row = (await db.execute(first_on(region, faction, advertiser.id))).first() if advertiser else None
    return row and f"{row[0]}-{row[1]}"


async def may_collect(db: AsyncSession, advertiser: User, region: Region, faction: Faction) -> bool:
    """Can the customers of this advertiser be told to pay them, in this region and faction?"""
    return (
        why_they_cannot_collect(advertiser) is None
        and (await db.execute(first_on(region, faction, advertiser.id))).first() is not None
        and await late_order(db, advertiser.id) is None
    )


def not_allowed(region: Region, faction: Faction) -> HTTPException:
    return HTTPException(
        403, f"You cannot collect gold in {place(region, faction)}: an admin has to allow it in Gold Receivers. Book it with an admin as "
             "the one who collects.",
    )


async def collects_with(db: AsyncSession, advertiser: User | None, region: Region, faction: Faction) -> tuple[str, str]:
    """The character that the customer pays, in an order that its advertiser books and collects. Refused with the reason if an
    admin has to collect it. `advertiser`: who earns with the order (order_service.who_earns)."""
    if advertiser is None or has_permission(advertiser, MANAGE_PAYMENTS):
        raise HTTPException(400, "You book it as an admin, so an admin collects its gold.")
    theirs = (await db.execute(first_on(region, faction, advertiser.id))).first()
    if not theirs or why_they_cannot_collect(advertiser):
        raise not_allowed(region, faction)
    if not (await db.execute(first_on(region, faction))).first():
        raise HTTPException(
            409, f"No admin receives gold in {place(region, faction)} now, so you could not hand it over. Book it with an admin as "
                 "the one who collects, or tell an admin.",
        )
    if late := await late_order(db, advertiser.id):
        since = time_mark(late.payment_submitted_at)
        if late.handed_over_at:
            raise HTTPException(
                409, f"You said that you handed over the gold of {late.order_number} when its day had passed. You can collect another order "
                     "when an admin writes it down.",
            )
        if late.collected_at:
            raise HTTPException(
                409, f"You have had the gold of {late.order_number} since {since}. Hand it over before you collect another order.",
            )
        customer = await db.get(User, late.customer_id)
        raise HTTPException(
            409, f"{customer.discord_username} says that they paid you for {late.order_number} on {since}. Hand it over, or tell an "
                 "admin with /ticket if they did not.",
        )
    if owes := (await debts(db, advertiser.id)).get(advertiser.id):
        raise HTTPException(409, f"You owe {owes:,}g. Pay it back, or let an admin collect this order: its commission pays it.")
    return tuple(theirs)


async def collects_in(db: AsyncSession, advertiser: User) -> list[PayTo]:
    """The places where they may collect, each one with the character that their customers pay there."""
    if why_they_cannot_collect(advertiser):
        return []
    rows = await db.scalars(
        select(GoldReceiver).where(GoldReceiver.advertiser_id == advertiser.id, GoldReceiver.is_active.is_(True))
        .distinct(GoldReceiver.region, GoldReceiver.faction)
        .order_by(GoldReceiver.region, GoldReceiver.faction, GoldReceiver.created_at, GoldReceiver.id)
    )
    return [_pay_to(row.character_name, row.character_realm, row.region, row.faction) for row in rows]


def _pay_to(character: str, realm: str, region: Region, faction: Faction) -> PayTo:
    return PayTo(character=character, realm=realm, region=region, faction=faction)


# --------------------------------------------------------------------------------------- when they may not any more


async def stop_collecting(db: AsyncSession, order: Order) -> None:
    """An admin collects this order from now on, and its customer has the whole time to pay. It keeps its advertiser and their rate:
    their commission is paid later, as in any order."""
    order.advertiser_collects = False
    if not order.stopped_collecting_at:  # it shows their character
        order.stopped_collecting_at = _utc_now_naive()
        order.pay_to_character = order.pay_to_realm = None
    await show_one(db, order)
    restart_period(order)


async def take_from_advertiser(db: AsyncSession, order: Order, admin: User) -> bool:
    """The customer paid an admin and not the advertiser: what is left is paid to the platform too. Returns whether it changed. Not
    once the hand-over is complete: what comes then is of a higher price."""
    if not order.advertiser_collects or order.hand_over_state == State.ARRIVED:
        return False
    await stop_collecting(db, order)
    await log_order_event(db, AuditAction.HAND_OVER, order, admin, details={"step": "moved", "why": "Its customer paid an admin"})
    return True


@dataclass
class Moved:
    """Not the order itself: what comes after it in the same pass can roll back, and that expires every object of the session."""
    order_id: UUID
    before: PayTo | None  # whom its customer was told to pay


async def move_unpaid(db: AsyncSession, *only: UUID) -> list[Moved]:
    """One pass: nobody goes on being told to pay an advertiser who may not collect there. The orders whose gold they have stay as
    they are. It commits each one, and the caller tells it (announce_moved). `only`: the orders of these advertisers."""
    unpaid = (
        Order.advertiser_collects, Order.status == OrderStatus.PENDING, Order.payment_submitted_at.is_(None),
        or_(Order.gold_paid.is_(None), Order.gold_paid == 0),
    )
    whose = [Order.advertiser_id.in_(only)] if only else []
    moved = []
    # Plain values, for the same reason as in Moved.
    for order_id, advertiser_id, region, faction in (await db.execute(
        select(Order.id, Order.advertiser_id, Order.region, Order.faction).where(*unpaid, *whose).order_by(Order.created_at)
    )).all():
        try:
            if await may_collect(db, await db.get(User, advertiser_id, populate_existing=True), region, faction):
                continue
            # If somebody else holds the row it is being paid, or it is changing: the next pass looks again.
            order = await db.scalar(
                select(Order).where(Order.id == order_id, *unpaid).with_for_update(skip_locked=True).execution_options(populate_existing=True)
            )
            if order is None:
                await db.rollback()
                continue
            before = order.pay_to and PayTo(**order.pay_to)
            await stop_collecting(db, order)
            await log_order_event(db, AuditAction.HAND_OVER, order, details={"step": "moved", "was_paid_to": named(before)})
            await db.commit()
            moved.append(Moved(order_id, before))
        except Exception:
            await db.rollback()
            logger.error("Could not take %s from its advertiser", order_id, exc_info=True)
    return moved


# ------------------------------------------------------------------------------------------- what they say of the gold


def can_say_it_was_paid(order: Order) -> bool:
    """Can its customer or its advertiser say now that it had been paid to the advertiser, once the order is cancelled or an admin
    collects it? Not if somebody wrote down gold, nor after an admin looked at it and closed it."""
    if order.gold_paid or order.refund_sent_at:
        return False
    if order.hand_over_state == State.MOVED:
        return order.status == OrderStatus.PENDING and order.payment_submitted_at is None
    return order.hand_over_state == State.CLOSED and not order.payment_rejection_reason


def _is_with_them(order: Order) -> None:
    """The gold is with its advertiser from now on, whoever says it."""
    refuse_without_price(order)
    order.advertiser_collects = True
    order.payment_submitted_at = _utc_now_naive()
    order.payment_rejection_reason = None


async def say_it_was_paid(db: AsyncSession, order: Order, person: User) -> None:
    """The customer says that they paid its advertiser, or the advertiser that they have the gold."""
    if order.gold_with_advertiser:
        raise HTTPException(409, "It was said already that this order is paid.")
    if order.hand_over_state != State.TO_COLLECT and not can_say_it_was_paid(order):
        if order.hand_over_state == State.CLOSED and order.payment_rejection_reason:
            raise HTTPException(409, "An admin has looked at the gold of this order already. Tell them with /ticket in Discord.")
        raise HTTPException(409, "This cannot be said of this order any more. If something is wrong, tell an admin with /ticket in Discord.")
    _is_with_them(order)
    if person.id == order.advertiser_id:
        order.collected_at = order.payment_submitted_at
    await log_order_event(db, AuditAction.HAND_OVER, order, person, details={
        "step": "collected", "says_it": "advertiser" if person.id == order.advertiser_id else "customer",
    })


async def say_it_was_handed_over(db: AsyncSession, order: Order, advertiser: User) -> bool:
    """The advertiser says that an admin has it. Returns whether they had not said before that they were paid."""
    if order.hand_over_state == State.HANDED_OVER:
        raise HTTPException(409, "You said it already. An admin is checking it.")
    if order.hand_over_state == State.ARRIVED:
        raise HTTPException(409, "An admin has the gold of this order already.")
    if order.hand_over_state not in (State.TO_COLLECT, State.TO_HAND_OVER):
        raise HTTPException(409, "You do not collect this order. If you have its gold, say it first with I Have the Gold.")
    first = not order.gold_with_advertiser
    if first:
        _is_with_them(order)
    now = _utc_now_naive()
    order.collected_at, order.handed_over_at = order.collected_at or now, now
    await log_order_event(db, AuditAction.HAND_OVER, order, advertiser, details={"step": "handed_over"})
    return first


# ------------------------------------------------------------------------------------------ an admin writes it down


async def _returned(db: AsyncSession, *orders: UUID) -> dict[UUID, int]:
    """What the customers got back since their orders were cancelled. gold_paid went down with it, and it had been handed over. Of an
    order that goes on, what went back has to be paid again."""
    cancelled = select(func.max(OrderTransitionHistory.created_at)).where(
        OrderTransitionHistory.order_id == Order.id, OrderTransitionHistory.to_value == OrderStatus.CANCELLED.value,
    ).correlate(Order).scalar_subquery()
    return {one: int(gold) for one, gold in await db.execute(
        select(Order.id, func.sum(Transaction.gold_amount)).join(Transaction, Transaction.order_id == Order.id).where(
            Order.id.in_(orders), Order.status == OrderStatus.CANCELLED, Transaction.type == TransactionType.REFUND,
            Transaction.created_at >= cancelled,
        ).group_by(Order.id)
    )} if orders else {}


async def _missing(db: AsyncSession, order: Order) -> int:
    """What is left of the price, once what arrived is taken off."""
    return order.total_gold - (order.gold_paid or 0) - (await _returned(db, order.id)).get(order.id, 0)


async def _people(db: AsyncSession, order: Order) -> tuple[User, User]:
    """Its customer and its advertiser."""
    return await db.get(User, order.customer_id), await db.get(User, order.advertiser_id)


async def refuse_while_they_have_it(db: AsyncSession, order: Order) -> None:
    """For what gives gold back: an admin has not all of it."""
    if order.gold_with_advertiser:
        _, advertiser = await _people(db, order)
        raise HTTPException(
            409, f"{advertiser.discord_username} still has {await _missing(db, order):,}g of this order. Write it down first.",
        )


def refuse_if_it_changed(now: int, arrived_before: int) -> None:
    """`now` is what is written down of an order, and `arrived_before` what whoever writes gold down saw. Two admins who write the same part
    would start it with half of its gold."""
    if meanwhile := now - arrived_before:
        what = f"{meanwhile:,}g of this order was written down a moment ago" if meanwhile > 0 else "The gold of this order changed a moment ago"
        raise HTTPException(409, f"{what}. Look at it again before you write more.")


async def who_gave_it(
    db: AsyncSession, order: Order, kind: TransactionType, gold: int, said: GivenBy, total_gold: int | None,
) -> User | None:
    """Whose word an admin writes down with this gold: the customer or the advertiser of an order that is or was collected. None in
    any other order, and for what is no payment. Refused if it is not clear, or if it cannot be true."""
    if not order.was_collected:
        if said.given_by == "advertiser":
            raise HTTPException(409, "An admin collects the gold of this order, so its customer gives it.")
        return None
    if kind == TransactionType.REFUND:
        await refuse_while_they_have_it(db, order)
    if kind != TransactionType.PAYMENT:
        return None
    if said.given_by is None:
        raise HTTPException(409, LOAD_AGAIN)
    if total_gold is not None and total_gold != order.total_gold:
        raise HTTPException(409, "Change the price on its own, before the gold is written down.")
    customer, advertiser = await _people(db, order)
    name = advertiser.discord_username
    if said.given_by == "customer":
        if order.gold_with_advertiser:
            raise HTTPException(
                409, f"This order says that its gold is with {name}. If {customer.discord_username} never paid them, close it with "
                     "Nobody Paid first.",
            )
        return customer
    most = await _missing(db, order)
    if order.hand_over_state == State.ARRIVED or order.status not in (OrderStatus.PENDING, OrderStatus.CANCELLED) or most <= 0:
        raise HTTPException(
            409, f"An admin has all the gold of this order already. What {name} pays back is written down in Advertiser Payouts.",
        )
    if gold > most:
        raise HTTPException(409, f"Only {most:,}g can arrive for this order.")
    return advertiser


async def write_hand_over(db: AsyncSession, order: Order, gold: int, admin: User) -> int:
    """Gold that its advertiser handed over. While more than their commission is missing, the order waits for the rest. Then what is
    missing is what they kept, and the order is paid, or the refund of a cancelled one opens. Returns what they kept."""
    if not order.gold_with_advertiser:
        _is_with_them(order)
    if order.status == OrderStatus.CANCELLED:
        write_down_late_gold(order, gold)
    else:
        order.gold_paid = (order.gold_paid or 0) + gold
    order.payment_rejection_reason = None
    order.collected_at = order.collected_at or _utc_now_naive()
    missing = await _missing(db, order)
    if missing > calculate_commission(order.total_gold, order.advertiser_commission_rate_bp):
        order.handed_over_at = None  # what they said was about this part
        return 0
    await _end_hand_over(db, order, missing, KEPT, admin)
    await confirm_if_paid(db, order, admin)
    return missing


async def _end_hand_over(db: AsyncSession, order: Order, missing: int, why: str, admin: User) -> None:
    """Nothing more has to come from its advertiser: `missing` is written down as theirs, and they have it already."""
    now = _utc_now_naive()
    if missing:
        advertiser = await db.get(User, order.advertiser_id)
        db.add_all([
            Transaction(
                order_id=order.id, type=TransactionType.PAYMENT, gold_amount=missing, character_received=advertiser.discord_username,
                realm_received="N/A", payment_method=PaymentMethod.OTHER, confirmed_by=admin.id, confirmed_by_discord_id=admin.discord_id,
                confirmed_at=now, notes=why,
            ),
            AdvertiserPayment(
                advertiser_id=advertiser.id, admin_id=admin.id, amount=missing, status=AdvertiserPaymentStatus.CONFIRMED.value,
                sent_at=now, confirmed_at=now, notes=why, kept_order_id=order.id, order_ids=json.dumps([str(order.id)]),
            ),
        ])
        order.gold_paid = (order.gold_paid or 0) + missing
    order.payment_submitted_at = None
    order.handed_over_at = order.handed_over_at or now
    # A higher price is paid to the platform from now on
    row = (await db.execute(first_on(order.region, order.faction))).first()
    order.pay_to_character, order.pay_to_realm = row or (None, None)


def never_arrived():
    """Condition on Transaction: it is what an advertiser kept or did not bring, so no character received it."""
    return (Transaction.payment_method == PaymentMethod.OTHER) & (Transaction.realm_received == "N/A") & Transaction.notes.in_(
        [KEPT, NOT_HANDED_OVER])


def is_theirs(payment: Transaction, advertiser: User) -> bool:
    """Did this gold come from its advertiser, or stay with them?"""
    return payment.paid_by_discord_id == advertiser.discord_id or payment.notes in (KEPT, NOT_HANDED_OVER)


# ---------------------------------------------------------------------------------------- what else an admin can say

What = Literal["paid", "not_arrived", "not_paid", "covered", "undo"]


@dataclass
class Decided:
    """What an admin said of the gold of an order, for who hears it (collected_notices.announce_decision)."""
    what: What
    before: OrderStatus
    gold: int = 0  # that the platform gives back from its own
    from_advertiser: bool = True  # what was undone, or a part of it


async def decide(db: AsyncSession, order: Order, what: What, reason: str, admin: User) -> Decided:
    """The five answers of an admin of the payments about gold that they cannot write down. Never of their own orders, nor of the ones that they do."""
    if not order.was_collected:
        raise HTTPException(409, "An admin collects the gold of this order.")
    await refuse_gold_of_ones_own(db, admin, order)
    decided, details = Decided(what, order.status), {}
    if what == "paid":
        _paid(order)
    elif what == "not_arrived":
        if order.hand_over_state != State.HANDED_OVER:
            raise HTTPException(409, "Its advertiser does not say that they handed it over.")
        order.handed_over_at = None
    elif what == "not_paid":
        await _nobody_paid(db, order, reason)
    elif what == "covered":
        if order.status != OrderStatus.CANCELLED or not order.gold_with_advertiser:
            raise HTTPException(409, "Only the gold of a cancelled order that is with its advertiser can be given back by the platform.")
        decided.gold = await _missing(db, order)
        await _end_hand_over(db, order, decided.gold, NOT_HANDED_OVER, admin)
        details = {"gold": decided.gold}
    else:
        rows = await _undo(db, order, admin, reason)
        decided.from_advertiser = order.advertiser_collects
        details = {"rows": rows}
    await log_order_event(db, AuditAction.HAND_OVER, order, admin, details={
        "step": "undone" if what == "undo" else what, "reason": reason, **details,
    })
    return decided


def _paid(order: Order) -> None:
    """Somebody paid its advertiser and neither of the two can say it any more, or has said it."""
    if order.gold_with_advertiser:
        raise HTTPException(409, "This order says already that its gold is with its advertiser.")
    waits = order.status == OrderStatus.PENDING and order.hand_over_state in (State.TO_COLLECT, State.MOVED)
    if order.gold_paid or order.refund_sent_at or not (waits or order.hand_over_state == State.CLOSED):
        raise HTTPException(409, "An admin has gold of this order, or it has gone on. Look at it again.")
    _is_with_them(order)


async def _nobody_paid(db: AsyncSession, order: Order, reason: str) -> None:
    """Nobody paid, or no more gold of a cancelled order will come."""
    if not order.gold_with_advertiser:
        raise HTTPException(409, "This order does not say that its gold is with its advertiser.")
    if order.status == OrderStatus.PENDING and order.gold_paid:
        raise HTTPException(409, f"{order.gold_paid:,}g of this order has arrived, so somebody paid it. If it has to end, cancel it.")
    order.payment_submitted_at = order.collected_at = order.handed_over_at = None
    order.payment_rejection_reason = reason
    if order.status == OrderStatus.PENDING:
        if order.stopped_collecting_at:  # an admin collected it before somebody said that it was paid
            await stop_collecting(db, order)
        else:
            restart_period(order)


# From these an order goes back to wait for its payment, and a cancelled one stays so.
CAN_BE_UNDONE = (OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.CANCELLED)


def may_undo(order: Order) -> bool:
    """Can what was written down in it be taken off, as far as the order says it? _undo looks at the ledger too."""
    return order.was_collected and bool(order.gold_paid) and order.status in CAN_BE_UNDONE and not order.refund_sent_at


async def _undo(db: AsyncSession, order: Order, admin: User, reason: str) -> list[dict]:
    """It was written down by mistake: all of it comes off, and an admin writes it again. Returns what there was."""
    if order.status not in CAN_BE_UNDONE:
        raise HTTPException(
            409, "This order has started, and what is written down stays. Get the difference from its advertiser, or cancel the order.",
        )
    rows = (await db.scalars(
        select(Transaction).where(Transaction.order_id == order.id, Transaction.type != TransactionType.PAYOUT).order_by(Transaction.created_at)
    )).all()
    if order.refund_sent_at or any(row.type == TransactionType.REFUND for row in rows):
        raise HTTPException(409, "Some of its gold was given back already, so what is written down stays.")
    if not rows:
        raise HTTPException(409, "No gold is written down in this order.")
    _, advertiser = await _people(db, order)
    writers = {one.id: one.discord_username for one in await db.scalars(select(User).where(User.id.in_({row.confirmed_by for row in rows})))}
    were = [{
        "gold": row.gold_amount, "character": f"{row.character_received}-{row.realm_received}", "written_by": writers.get(row.confirmed_by),
        "at": row.created_at.isoformat(), "from": "advertiser" if is_theirs(row, advertiser) else "customer",
    } for row in rows]
    theirs = any(is_theirs(row, advertiser) for row in rows)
    for row in rows:
        await db.delete(row)
    for payment in await db.scalars(select(AdvertiserPayment).where(
        AdvertiserPayment.kept_order_id == order.id, AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value,
    )):
        payment.cancel()
    order.gold_paid = 0
    back = {"actor_type": ActorType.ADMIN, "actor_id": admin.id, "reason": reason, "is_override": True}
    if order.status == OrderStatus.ROLLING:
        await execute_status_transition(db, order, OrderStatus.CONFIRMED, **back)
        await reset_round(db, order)
    if order.status == OrderStatus.CONFIRMED:
        await execute_status_transition(db, order, OrderStatus.PENDING, **back)
    order.handed_over_at = None
    if theirs:
        _is_with_them(order)
        order.collected_at = order.payment_submitted_at
        if not order.stopped_collecting_at:
            await _show_theirs(db, order)
    else:  # an admin collects it, and it waits for its payment again
        order.payment_submitted_at = order.collected_at = None
        restart_period(order)
        await show_one(db, order)
    return were


async def _show_theirs(db: AsyncSession, order: Order) -> None:
    """The character of its advertiser again. Without one, if nobody had paid them an admin collects it."""
    row = (await db.execute(first_on(order.region, order.faction, order.advertiser_id))).first()
    if row:
        order.pay_to_character, order.pay_to_realm = row
    else:
        order.stopped_collecting_at = _utc_now_naive()


# ------------------------------------------------------------------------------------------- what each one reads


@dataclass
class _Sums:
    """What the database says of an order, for several of them at once."""
    kept: dict[UUID, int]
    returned: dict[UUID, int]

    def missing(self, order: Order) -> int:
        """As _missing."""
        return order.total_gold - (order.gold_paid or 0) - self.returned.get(order.id, 0)


async def _sums(db: AsyncSession, orders: Iterable[Order]) -> _Sums:
    ids = [order.id for order in orders]
    return _Sums(await kept_of(db, *ids), await _returned(db, *ids))


def _before(order: Order) -> datetime | None:
    return order.payment_submitted_at + LATE if order.gold_with_advertiser else None


def _summary(order: Order, sums: _Sums) -> dict:
    keep = order_commission(order, 0)
    return {
        "state": order.hand_over_state, "is_cancelled": order.status == OrderStatus.CANCELLED, "kept": sums.kept.get(order.id, 0),
        "left": 0 if order.hand_over_state == State.ARRIVED else max(0, sums.missing(order) - keep), "before": _before(order),
        "is_late": is_late(order),
    }


async def summaries(db: AsyncSession, orders: Sequence[Order]) -> dict[UUID, HandOverSummary]:
    """Where the gold of each one is, for a list. The orders that an admin has always collected are not there."""
    collected = [order for order in orders if order.was_collected]
    sums = await _sums(db, collected)
    return {order.id: HandOverSummary(**_summary(order, sums)) for order in collected}


async def hand_overs(db: AsyncSession, orders: Sequence[Order]) -> dict[UUID, HandOver]:
    """The whole of it, for the advertiser of each one and for the admins. The orders that nobody else collected are not there."""
    collected = [order for order in orders if order.was_collected]
    if not collected:
        return {}
    sums = await _sums(db, collected)
    owed = await debts(db, *{order.advertiser_id for order in collected})
    names = {one.id: one.discord_username for one in await db.scalars(select(User).where(User.id.in_({order.customer_id for order in collected})))}
    vaults = {}
    for region, faction in {(order.region, order.faction) for order in collected}:
        row = (await db.execute(first_on(region, faction))).first()
        vaults[region, faction] = _pay_to(*row, region, faction) if row else None
    seen = {}
    for order in collected:
        summary, kept, owes = _summary(order, sums), sums.kept.get(order.id, 0), owed.get(order.advertiser_id, 0)
        mark, to = order.payment_submitted_at if order.gold_with_advertiser else None, vaults[order.region, order.faction]
        seen[order.id] = HandOver(
            **summary, customer=names[order.customer_id], price=order.total_gold, keep=order_commission(order, 0),
            commission=calculate_commission(order.total_gold, order.advertiser_commission_rate_bp or 0),
            rate_display=format_rate_display(order.advertiser_commission_rate_bp or 0),
            arrived=max(0, (order.gold_paid or 0) + sums.returned.get(order.id, 0) - kept),
            code=order.verification_code if order.advertiser_collects else None,
            collect_with=PayTo(**order.pay_to) if order.hand_over_state == State.TO_COLLECT and order.pay_to else None, to=to, since=mark,
            only_customer_says=mark is not None and order.collected_at is None, can_say_paid=can_say_it_was_paid(order), owes=owes,
            pay_back_to=to if owes else None,
        )
    return seen


async def hand_over_of(db: AsyncSession, order: Order) -> HandOver | None:
    return (await hand_overs(db, [order])).get(order.id)


async def collected_by(db: AsyncSession, orders: Sequence[Order]) -> dict[UUID, CollectedBy]:
    """What the customer of each one reads, and an admin of how it is said to them."""
    collected = [order for order in orders if order.was_collected]
    sums = await _sums(db, collected)
    names = {one.id: one.discord_username for one in await db.scalars(
        select(User).where(User.id.in_({order.advertiser_id for order in collected}))
    )} if collected else {}
    return {order.id: CollectedBy(
        name=names[order.advertiser_id], has=sums.missing(order) if order.gold_with_advertiser else 0, before=_before(order),
        until=None if order.advertiser_collects else order.stopped_collecting_at, can_say_paid=can_say_it_was_paid(order),
    ) for order in collected}


async def say_who_collects(db: AsyncSession, user: User, *answers: tuple[Order, BaseModel], brief: bool = False) -> None:
    """Write in each answer what `user` may read of an order that its advertiser collects: its customer who has their gold, its
    advertiser what they hand over, and an admin the two. A booster reads none of it. `brief`: they are of a list."""
    answers = [(order, answer) for order, answer in answers if order.was_collected]
    if not answers:
        return
    admin = has_permission(user, MANAGE_ORDERS) or has_permission(user, MANAGE_PAYMENTS)
    theirs = [order for order, _ in answers if admin or order.customer_id == user.id]
    for_customers = await collected_by(db, theirs) if theirs else {}
    booked = [order for order, _ in answers if admin or order.advertiser_id == user.id]
    for_advertisers = await (summaries if brief else hand_overs)(db, booked) if booked else {}
    for order, answer in answers:
        if order.id in for_customers and "collected_by" in type(answer).model_fields:
            answer.collected_by = for_customers[order.id]
        if order.id in for_advertisers and "hand_over" in type(answer).model_fields:
            answer.hand_over = for_advertisers[order.id]


async def what_they_have(db: AsyncSession, user: User) -> str | None:
    """What an admin reads when this account cannot collect any more: the gold that it still has, and what it owes. Or nothing."""
    orders = list(await db.scalars(select(Order).where(Order.advertiser_id == user.id, Order.gold_with_advertiser)))
    sums = await _sums(db, orders)
    gold, customers = sum(sums.missing(order) for order in orders), len({order.customer_id for order in orders})
    owes = (await debts(db, user.id)).get(user.id, 0)
    has = f"has {gold:,}g of {counted(customers, 'customer')}" if gold else None
    parts = ", and ".join(filter(None, [has, f"owes {owes:,}g" if owes else None]))
    return f"{user.discord_username} {parts}. See Advertiser Payouts." if parts else None


async def pay_back_to(db: AsyncSession, advertiser_id: UUID) -> PayTo | None:
    """Where somebody who owes gold pays it: the character of the place of their last order that has one."""
    row = await db.scalar(
        select(GoldReceiver).join(Order, (Order.region == GoldReceiver.region) & (Order.faction == GoldReceiver.faction))
        .where(Order.advertiser_id == advertiser_id, GoldReceiver.is_active.is_(True), OF_THE_PLATFORM)
        .order_by(Order.created_at.desc(), GoldReceiver.created_at, GoldReceiver.id).limit(1)
    )
    return row and _pay_to(row.character_name, row.character_realm, row.region, row.faction)


async def to_hand_over(db: AsyncSession, advertiser_id: UUID) -> dict[str, int]:
    """The gold that an advertiser has still to hand over, and of how many orders. Not what they say that they handed over."""
    orders = list(await db.scalars(select(Order).where(
        Order.advertiser_id == advertiser_id, Order.gold_with_advertiser, Order.handed_over_at.is_(None),
    )))
    return {"gold": sum(one.left for one in (await summaries(db, orders)).values()), "orders": len(orders)}
