"""A customer in a run: they buy a seat, it is theirs when its payment is confirmed, and it follows the run. And how each one reads it.

One set of rules for the web and for Discord. A seat is an order, so its payment, its receipt and its refund are the ones of every
order. What is of its run is here: allow_change is the door of execute_status_transition, where the last seat is of one customer whoever
confirms it and from wherever, and follow_run does to each seat what happened to its run.

The order of the locks is in raid_runs.py: the seat, its run, and then a sale and the balances.
"""
import logging
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, NamedTuple

from fastapi import BackgroundTasks, HTTPException
from pydantic import BaseModel
from sqlalchemy import Row, and_, bindparam, inspect, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.audit import AuditAction
from app.models.marketing import Affiliate
from app.models.order import (
    ActorType, BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, TransitionType, _utc_now_naive,
)
from app.models.raid import NOT_CLOSED, TAKES_A_SEAT, RaidRun, RaidRunPrice, RaidSeat, RaidSignup
from app.models.user import User
from app.schemas.raid import MySeat, PublicRun, SeatBuy, SeatChoice, SeatOfOrder, SeatPage, SeatPrice
from app.services import raid_notices, raid_runs
from app.services.audit_service import log_audit_event, log_order_event
from app.services.dispute_refunds import say_what_was_balance
from app.services.order_service import (
    OrderPrice, balances_of, generate_order_number, given_before, pay_with_balance, refuse_another_price, refuse_more_unpaid, refuse_suspended,
    sale_price, take_the_sale, unique_verification_code,
)
from app.services.payment_deadline import UNPAID_REASON, full_period, restart_period
from app.services.raid_night import can_object
from app.services.raid_pay import Parts, parts_of, share_of
from app.services.raid_runs import (
    IS_OVER, People, WITH_ITS_RAID, as_public, how_it_is, how_they_get_in, is_coming, left_to_buy, lock_run, people_in, places_left,
    refuse_other_faction, run_of_number,
)
from app.services.marketing_service import marketing_service
from app.services.referral_service import Code, bring_code, keep_code
from app.wow_classes import CLASSES, role_of

if TYPE_CHECKING:
    from app.routers.orders._helpers import Earned

logger = logging.getLogger(__name__)

LIVE = (OrderStatus.PENDING, *TAKES_A_SEAT)
# How a run is when its seats start, and when they end
PLAYED = {OrderStatus.IN_PROGRESS: ("in_progress", "reported", "completed"), OrderStatus.COMPLETED: ("completed",)}


# ------------------------------------------------------------------------------------- what is left of it


def _is_sent(order: Order) -> bool:
    """The same as raid_runs.is_sent, for an order that has been read."""
    return order.status == OrderStatus.PENDING and (order.payment_submitted_at is not None or bool(order.gold_paid))


def _is_taken(run: RaidRun, people: People, bought: Sequence[RaidRunPrice], *, but_sent: bool = False) -> str | None:
    """What somebody else has of what an order bought. None: there is room for it. With `but_sent`, also who says that they paid."""
    if not places_left(run, people, but_sent=but_sent):
        return f"the last seat of {run.name} is taken"
    gone = next((line for line in bought if not places_left(run, people, line, but_sent=but_sent)), None)
    return f"“{gone.name}” is taken in {run.name}" if gone else None


def _has_to_wait(run: RaidRun, people: People, order: Order, bought: Sequence[RaidRunPrice]) -> bool:
    """Somebody else has what this order bought, or says that they paid for it: its customer does not send its gold now, nor the rest of it.
    What the order holds itself, because a part of it arrived, is of nobody else."""
    if order.status != OrderStatus.PENDING or order.payment_submitted_at is not None:
        return False
    if order.gold_paid:
        people = replace(people, sent=people.sent - 1, sent_of=people.sent_of - Counter(line.id for line in bought))
    return _is_taken(run, people, bought, but_sent=True) is not None


def _is_closed(run: RaidRun) -> bool:
    """Nobody pays for a seat of it any more. What was sent before can still be confirmed until it starts."""
    return run.status != "scheduled" or run.sales_close_at <= _utc_now_naive()


def _bought(run: RaidRun, seat: RaidSeat) -> list[RaidRunPrice]:
    """The type of a seat, and its item if it has one. The run comes with its prices."""
    return [line for line in run.prices if line.id in (seat.run_price_id, seat.item_id)]


async def _seat_of(db: AsyncSession, order: Order) -> RaidSeat:
    return await db.scalar(select(RaidSeat).where(RaidSeat.order_id == order.id).execution_options(populate_existing=True))


def _refuse_payment(run: RaidRun, why: str) -> HTTPException:
    """For the admin who confirms it: what they can do now."""
    room = "Make room for it in the run and confirm it, or give" if run.status == "scheduled" else "Give"
    return HTTPException(409, f"{why}. {room} the gold back")


async def _why_no_seat(db: AsyncSession, run: RaidRun, order: Order) -> str | None:
    """Why the payment of this order cannot be confirmed. None: it can."""
    if run.status != "scheduled":
        return f"No seat left: {how_it_is(run)}"
    why = _is_taken(run, (await people_in(db, [run]))[run.id], _bought(run, await _seat_of(db, order)))
    return why and f"No seat left: {why}"


# ----------------------------------------------------------------------------------------------- the door


async def _lock_its_run(db: AsyncSession, order: Order) -> RaidRun:
    """The run of an order that is locked. Everybody who takes a seat or leaves one waits here for the one before."""
    return await db.scalar(
        select(RaidRun).where(RaidRun.id == order.raid_run_id).options(*WITH_ITS_RAID).with_for_update(of=RaidRun)
        .execution_options(populate_existing=True)
    )


async def allow_change(db: AsyncSession, order: Order, new: OrderStatus, by_its_run: bool) -> None:
    """What a seat can become, for execute_status_transition. A seat is taken here and nowhere else.

    It starts and ends with its run (`by_its_run`), nobody rolls for it, and one that is reserved does not go back: it is cancelled, or it
    stays.
    """
    old = order.status
    if (old, new) == (OrderStatus.PENDING, OrderStatus.CANCELLED):
        return  # it holds nothing
    run = await _lock_its_run(db, order)
    if (old, new) == (OrderStatus.PENDING, OrderStatus.CONFIRMED):
        if why := await _why_no_seat(db, run, order):
            raise _refuse_payment(run, why)
    elif new == OrderStatus.CANCELLED:
        if run.status not in ("scheduled", "cancelled"):
            raise HTTPException(409, f"{how_it_is(run)}, so its seats cannot be cancelled")
    elif new == OrderStatus.ROLLING:
        raise HTTPException(409, f"This order is a seat of {run.name}: nobody rolls for it")
    elif new in (OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED):
        if by_its_run and run.status in PLAYED[new]:
            return
        raise HTTPException(409, f"This order is a seat of {run.name}: it starts and ends with its run")
    else:
        raise HTTPException(409, f"This seat of {run.name} is reserved. If its gold has to go back, cancel the order")


async def seat_is_taken(db: AsyncSession, order: Order) -> str | None:
    """Why gold that arrives now for this seat goes back. None: it is no seat that waits for its payment, or there is room for it. The
    order is locked."""
    if not order.raid_run_id or order.status != OrderStatus.PENDING:
        return None
    return await _why_no_seat(db, await _lock_its_run(db, order), order)


async def refuse_without_seat(db: AsyncSession, order: Order) -> None:
    """A part of a payment does not wait for a seat that is not there: it goes back as the whole of it does."""
    if why := await seat_is_taken(db, order):
        raise _refuse_payment(await _lock_its_run(db, order), why)


async def end_without_seat(db: AsyncSession, order: Order, admin: User) -> None:
    """Give the gold back: it arrived for a seat that somebody else has. The order is cancelled, and whoever calls this writes down the gold,
    which waits for the receipt of every refund. The order is locked."""
    from app.routers.orders import _settlement  # it imports what imports this module
    from app.services.state_machine import execute_status_transition

    if not order.raid_run_id or order.status != OrderStatus.PENDING:
        raise HTTPException(409, "This order is not a seat of a run: confirm its payment, or cancel it" if not order.raid_run_id
                            else f"This seat is {order.status.value.replace('_', ' ')} already")
    run = await _lock_its_run(db, order)
    if await _why_no_seat(db, run, order) is None:
        raise HTTPException(409, f"There is a seat for it in {run.name}: confirm the payment")
    await execute_status_transition(
        db, order, OrderStatus.CANCELLED, ActorType.ADMIN, admin.id, reason=f"No seat was left in {run.name}",
    )
    await _settlement.settle_cancellation(db, order, admin)
    await log_order_event(db, AuditAction.ORDER_CANCELLED, order, admin, details={"reason": f"No seat was left in {run.name}"})


# ------------------------------------------------------------------------------------------------- buying


async def _seat_in(db: AsyncSession, run: RaidRun, who: User) -> Order | None:
    """The seat that somebody has in a run, paid or not."""
    return await db.scalar(select(Order).where(
        Order.raid_run_id == run.id, Order.customer_id == who.id, Order.status != OrderStatus.CANCELLED,
    ).execution_options(populate_existing=True))


async def why_not_buy(db: AsyncSession, run: RaidRun, who: User | None, people: People, order: Order | None = None) -> str | None:
    """Why this customer cannot buy a seat of a run now. None: they can. `who`: None if they have no account yet. `order`: the seat that they have
    in it, for whoever has read it already."""
    if not is_coming(run, now := _utc_now_naive()) or run.sales_close_at <= now:
        return f"The sales of {run.name} are closed"
    if who and (order := order or await _seat_in(db, run, who)):
        return f"You have a seat in {run.name} already: {order.order_number}. A friend buys theirs with their own account"
    if who and await db.scalar(select(RaidSignup.booster_id).where(
        RaidSignup.run_id == run.id, RaidSignup.booster_id == who.id, RaidSignup.status.in_(("applied", "accepted")),
    )):
        return f"You signed up as a booster of {run.name}, so you cannot buy a seat in it"
    return None if left_to_buy(run, people) else f"{run.name} is full"


def _choice(run: RaidRun, data: SeatChoice, people: People) -> tuple[RaidRunPrice, RaidRunPrice | None]:
    """The two lines of the run that they chose, if they are for sale."""
    lines = []
    for kind, ident in (("seat", data.price_id), ("item", data.item_id)):
        line = next((one for one in run.prices if one.id == ident and one.kind == kind and one.is_active), None) if ident else None
        if ident and line is None:
            raise HTTPException(409, f"{run.name} does not sell this any more. Load the page again")
        if line and not places_left(run, people, line):
            raise HTTPException(409, f"“{line.name}” is sold out in {run.name}")
        lines.append(line)
    return lines[0], lines[1]


async def _price_of(db: AsyncSession, run: RaidRun, line: RaidRunPrice, item: RaidRunPrice | None) -> OrderPrice:
    """The type of seat with the sale of the raid, and the item at its whole price."""
    sale, extra = await marketing_service.get_flash_sale_for_service(db, run.service_id, run.service.category.value), item.price if item else 0
    return OrderPrice(total=(sale_price(line.price, sale) if sale else line.price) + extra, full=line.price + extra, sale=sale)


async def _read_for_sale(db: AsyncSession, number: int, who: User | None, *, lock: bool = False) -> tuple[RaidRun, People]:
    """The run, for somebody who buys in it. Refused if they cannot."""
    run = await (lock_run if lock else run_of_number)(db, number)
    people = (await people_in(db, [run]))[run.id]
    if why := await why_not_buy(db, run, who, people):
        raise HTTPException(409, why)
    return run, people


async def seat_price(db: AsyncSession, number: int, data: SeatChoice, who: User | None) -> SeatPrice:
    """What a customer reads before they confirm, worked out as the order does it. The order looks at it again."""
    refuse_suspended(who)
    run, people = await _read_for_sale(db, number, who)
    line, item = _choice(run, data, people)
    price = await _price_of(db, run, line, item)
    affiliate, milestones = await balances_of(db, who) if who else (0, 0)
    payment = await pay_with_balance(
        db, who, price.total, affiliate=affiliate if data.use_affiliate_balance else 0,
        milestones=milestones if data.use_loyalty_balance else 0, spend=False,
    ) if who else None
    return SeatPrice(
        seat=price.total - (item.price if item else 0), full_seat=line.price, item=item.price if item else 0, price=price.total,
        loyalty_discount_gold=payment.loyalty.gold if payment and payment.loyalty else 0,
        loyalty_discount_display=payment.loyalty.name if payment and payment.loyalty else None,
        affiliate_balance=affiliate, loyalty_balance=milestones, affiliate_balance_used=payment.affiliate if payment else 0,
        loyalty_balance_used=payment.milestones if payment else 0, to_pay=payment.to_pay if payment else price.total,
    )


async def asked_before(db: AsyncSession, number: int, data: SeatBuy, who: User) -> Order | None:
    """The seat of a page that asks for it again because the answer was lost (order_service.given_before)."""
    if not data.order_id:
        return None
    seat = await db.get(RaidSeat, data.order_id)
    same = ("character_name", "character_realm", "character_class", "faction")

    def is_this(order: Order) -> bool:
        return (
            seat is not None and order.raid_run is not None and order.raid_run.number == number
            and (seat.run_price_id, seat.item_id) == (data.price_id, data.item_id)
            and all(getattr(order, name) == getattr(data, name) for name in same)
        )

    return await given_before(db, data.order_id, who.discord_id, is_this)


async def buy_seat(db: AsyncSession, number: int, data: SeatBuy, who: User, source: str, code: Code | None = None) -> Order:
    """The order of a seat. It holds nothing until its payment is sent, and it is theirs when that is confirmed: at once, if the balance
    covers it all. `code`: who brought them (referral_service.read_code). The caller commits, and tells it (announce_seat)."""
    from app.services.payment_confirmation import confirm_payment  # it imports what imports this module
    from app.services.state_machine import record_transition

    refuse_suspended(who)
    run, people = await _read_for_sale(db, number, who, lock=True)
    line, item = _choice(run, data, people)
    if run.armor and CLASSES[data.character_class].armor != run.armor:
        names = ", ".join(one.name for one in CLASSES.values() if one.armor == run.armor)
        raise HTTPException(400, f"{run.name} is only for the classes that wear {run.armor}: {names}")
    refuse_other_faction(run.faction, data.faction)
    try:
        price = await take_the_sale(db, lambda: _price_of(db, run, line, item), customer_id=who.id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    refuse_another_price(data.expected_price, price.total)
    code = await bring_code(db, who, code, "raid_seat")
    payment = await pay_with_balance(
        db, who, price.total, affiliate=price.total if data.use_affiliate_balance else 0,
        milestones=price.total if data.use_loyalty_balance else 0, expected_to_pay=data.expected_to_pay,
    )
    await refuse_more_unpaid(db, who)
    await keep_code(db, who, code)
    loyalty = payment.loyalty
    # The discount is of the whole price: what is of the item is what the price would be without it
    alone = price.total - (item.price if item else 0)
    item_gold = (price.total - alone) - ((loyalty.gold if loyalty else 0) - (alone * loyalty.percentage // 100 if loyalty else 0))
    order = Order(
        id=data.order_id or uuid.uuid4(), order_number=await generate_order_number(db), verification_code=await unique_verification_code(db),
        customer_id=who.id, service_id=run.service_id, game_id=run.service.game_id, raid_run_id=run.id, raid_run=run,
        status=OrderStatus.PENDING, total_gold=payment.to_pay, gold_paid=0, affiliate_balance_used=payment.affiliate,
        loyalty_balance_used=payment.milestones, loyalty_discount_percentage=loyalty.percentage if loyalty else None,
        loyalty_tier_at_creation=loyalty.tier if loyalty else None, loyalty_discount_gold=loyalty.gold if loyalty else None,
        flash_sale_id=price.sale.id if price.sale else None, character_name=data.character_name, character_realm=data.character_realm,
        character_class=data.character_class, faction=data.faction, region=run.region,
        payment_due_at=full_period(OrderStatus.PENDING, payment.to_pay, 0, None, run.sales_close_at),
    )
    db.add(order)
    await db.flush()
    db.add(RaidSeat(order_id=order.id, run_price_id=line.id, item_id=item.id if item else None, item_gold=item_gold))
    await record_transition(
        db, order.id, TransitionType.STATUS, None, OrderStatus.PENDING.value, ActorType.CUSTOMER, who.id,
    )
    await log_audit_event(
        db, AuditAction.ORDER_CREATED, who, resource_type="order", resource_id=order.order_number,
        resource_name=f"{order.order_number} - {run.service.name}",
        details={
            "source": source, "run": run.name, "seat": line.name, **({"item": item.name} if item else {}), "total_gold": order.total_gold,
            "character_name": order.character_name, **({"flash_sale": price.sale.name} if price.sale else {}),
            **({"affiliate_balance_used": payment.affiliate} if payment.affiliate else {}),
            **({"loyalty_balance_used": payment.milestones} if payment.milestones else {}),
            **({"loyalty_discount_gold": loyalty.gold} if loyalty else {}),
        },
    )
    await db.flush()
    if order.paid_with_balance:
        await confirm_payment(db, order, admin=None, client_ip=None)
    return order


# --------------------------------------------------------------------------------- cancelling, not coming


async def refuse_to_cancel(db: AsyncSession, order: Order) -> None:
    """A customer cancels their seat: before it is paid at any time, and after that until the limit of its run. The order is locked."""
    if order.status == OrderStatus.PENDING:
        return
    run = await _lock_its_run(db, order)
    if order.status != OrderStatus.CONFIRMED or run.status != "scheduled":
        raise HTTPException(409, f"{how_it_is(run)}, so its seats cannot be cancelled")
    if run.cancel_until <= _utc_now_naive():
        raise HTTPException(
            409, "It is too late to cancel this seat for its gold: the limit has passed. You can say that you cannot come, without gold back",
        )


def no_seat_in(run: RaidRun) -> HTTPException:
    return HTTPException(409, f"You have no seat in {run.name}")


async def order_in(db: AsyncSession, number: int, who: User) -> Order:
    """The order of the seat that somebody has in a run. Refused if they have none."""
    run = await run_of_number(db, number)
    if order := await _seat_in(db, run, who):
        return order
    raise no_seat_in(run)


async def say_absent(db: AsyncSession, number: int, who: User, source: str, tasks: BackgroundTasks) -> None:
    """They cannot come, and it is too late to cancel: nothing is given back, and their place in the run stays theirs. Whoever leads it
    knows it."""
    order = await db.scalar(
        select(Order).where(Order.id == (await order_in(db, number, who)).id).with_for_update().execution_options(populate_existing=True)
    )
    run = await _lock_its_run(db, order)
    if order.status != OrderStatus.CONFIRMED or run.status != "scheduled":
        raise HTTPException(409, "This seat is not paid: cancel it" if order.status == OrderStatus.PENDING else f"You have no seat in {run.name}")
    if run.cancel_until > _utc_now_naive():
        raise HTTPException(409, "You can still cancel your seat and get everything back")
    seat = await _seat_of(db, order)
    if seat.is_absent:
        raise HTTPException(409, f"Its leader knows already that you cannot come to {run.name}")
    seat.is_absent = True
    await log_order_event(db, AuditAction.RAID_SEAT_ABSENT, order, who, details={"source": source, "run": run.name})
    await db.commit()
    await raid_notices.tell_absent_customer(db, run, order, tasks)
    raid_runs.announce_run(run, tasks)
    await raid_notices.refresh_pages(db, run, [])


# -------------------------------------------------------------------------------- the seats follow their run


async def seat_changed(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """After the commit of whatever changed a seat, or its payment: the others of its run follow, and everybody who shows the run shows how
    it is now."""
    await follow_run(db, order.raid_run_id, tasks)
    run = await _read_run(db, order.raid_run_id)
    raid_runs.announce_run(run, tasks)
    await raid_notices.refresh_pages(db, run, [await db.get(User, order.customer_id)])


async def _read_run(db: AsyncSession, run_id: uuid.UUID) -> RaidRun:
    return await db.scalar(select(RaidRun).where(RaidRun.id == run_id).options(*WITH_ITS_RAID).execution_options(populate_existing=True))


def _why_it_ends(run: RaidRun, people: People, order: Order, bought: Sequence[RaidRunPrice]) -> str | None:
    """Why a seat does not go on with its run. None: it does. A payment that somebody says that they sent is never cancelled for the others:
    an admin looks for it first. One that arrived only in part is, when nobody can have the seat with the rest. After the sales close that rest
    can be in the mail, so an admin decides (raid_notices tells them)."""
    if run.status == "cancelled":
        return f"{run.name} is cancelled"
    if order.status != OrderStatus.PENDING or order.payment_submitted_at is not None:
        return None
    if run.status != "scheduled" or not order.gold_paid and _is_closed(run):
        return UNPAID_REASON
    taken = _is_taken(run, people, bought)
    return taken and f"Do not send the gold: {taken}"


class Followed(NamedTuple):
    """A seat that followed its run now. If it ended well, what it gave and what went back of it."""
    order: Order
    earned: "Earned | None" = None
    back: Parts | None = None


def _behind():
    """Condition on Order and its RaidRun: the seat has not followed its run, or nobody has paid it."""
    return or_(
        Order.status == OrderStatus.PENDING, and_(RaidRun.status == "cancelled", Order.status.in_(LIVE)),
        and_(RaidRun.status.in_(("in_progress", "reported")), Order.status == OrderStatus.CONFIRMED),
        and_(RaidRun.status == "completed", Order.status.in_(NOT_CLOSED)),
    )


async def _seats_behind(db: AsyncSession, run_id: uuid.UUID) -> Sequence[Row]:
    """Those seats, the oldest first, each one with what it bought: what _has_to_follow and _has_something_to_hear look at."""
    return (await db.execute(
        select(
            Order.id, Order.status, Order.payment_submitted_at, Order.gold_paid, Order.payment_due_at, RaidSeat.run_price_id, RaidSeat.item_id,
            RaidSeat.told_to_wait,
        ).join(RaidRun, RaidRun.id == Order.raid_run_id).outerjoin(RaidSeat, RaidSeat.order_id == Order.id)
        .where(Order.raid_run_id == run_id, _behind()).order_by(Order.created_at)
    )).all()


def _has_to_follow(run: RaidRun, people: People, seat: Row) -> bool:
    """Is there something for _follow to do with this one? It looks again once the seat is locked."""
    return (
        seat.status in NOT_CLOSED and run.status in PLAYED[OrderStatus.IN_PROGRESS]
        or _why_it_ends(run, people, seat, _bought(run, seat)) is not None
        or seat.payment_due_at is not None and seat.payment_due_at > run.sales_close_at
    )


def _has_something_to_hear(run: RaidRun, people: People, seat: Row) -> bool:
    """The same, for _tell_if_they_wait."""
    return (
        seat.status == OrderStatus.PENDING and seat.payment_submitted_at is None and not _is_closed(run)
        and _has_to_wait(run, people, seat, _bought(run, seat)) != seat.told_to_wait
    )


async def _follow(db: AsyncSession, order_id: uuid.UUID) -> Followed | None:
    """One seat, saved on its own. None if nothing changed. If somebody else holds it, it is changing: the next pass looks again."""
    from app.routers.orders import _settlement  # it imports what imports this module
    from app.services.state_machine import execute_status_transition

    order = await db.scalar(
        select(Order).where(Order.id == order_id, Order.status.not_in((OrderStatus.CANCELLED, OrderStatus.COMPLETED)))
        .with_for_update(skip_locked=True).execution_options(populate_existing=True)
    )
    if order is None:
        await db.commit()
        return None
    run, earned, back = await _read_run(db, order.raid_run_id), None, None
    if order.status in NOT_CLOSED and run.status in PLAYED[OrderStatus.IN_PROGRESS]:
        starts, ends = order.status == OrderStatus.CONFIRMED, run.status == "completed"
        if starts:
            await execute_status_transition(db, order, OrderStatus.IN_PROGRESS, ActorType.SYSTEM, None, by_its_run=True)
        if ends:
            earned, back = await _close_seat(db, order)
        await db.commit()
        return Followed(order, earned, back) if starts or ends else None
    there, bought = People(), []
    if run.status == "scheduled":
        there, bought = (await people_in(db, [run]))[run.id], _bought(run, await _seat_of(db, order))
    why = _why_it_ends(run, there, order, bought)
    if why is None:
        if order.payment_due_at and order.payment_due_at > run.sales_close_at:  # the run moved
            order.payment_due_at = run.sales_close_at
        await db.commit()
        return None
    await execute_status_transition(db, order, OrderStatus.CANCELLED, ActorType.SYSTEM, None, reason=why)
    await _settlement.settle_cancellation(db, order, None, because=run.name)
    await db.commit()
    return Followed(order)


async def _close_seat(db: AsyncSession, order: Order) -> tuple["Earned", Parts | None]:
    """A seat of a run that an admin closed: its price goes down by what they decided, and everybody who finished gets a share of the rest,
    saved in it as the ones of every order. Returns what the order gave and what went back. The order is locked, and whoever calls this
    commits."""
    from app.routers.orders import _settlement  # it imports what imports this module
    from app.services.state_machine import execute_status_transition

    run, seat = await _lock_its_run(db, order), await _seat_of(db, order)  # before any account
    crew = list(await db.scalars(
        select(RaidSignup).where(RaidSignup.run_id == run.id, RaidSignup.status == "finished").order_by(RaidSignup.booster_id)
    ))
    back = min(seat.to_return or 0, order.booster_pay_base)
    each = share_of(
        order.booster_pay_base - back, rate_bp=run.boosters_rate_bp, extra_bp=run.leader_extra_bp, boosters=len(crew),
    )
    if back and order.affiliate_balance_used:  # before every other account, as an order that is made does
        await db.execute(select(Affiliate.id).where(Affiliate.user_id == order.customer_id).with_for_update(key_share=True))
    order.required_boosters = len(crew)
    for one in crew:
        role, leads = role_of(one.character_class, one.spec), one.booster_id == run.leader_id
        db.add(OrderBooster(
            order_id=order.id, booster_id=one.booster_id, role=BoosterRole.LEAD if leads else BoosterRole(role), game_role=role,
            status=OrderBoosterStatus.COMPLETED, payout_amount=each.leader if leads else each.share, invited_at=run.started_at,
            accepted_at=run.started_at, completed_at=run.ended_at,
        ))
    await execute_status_transition(db, order, OrderStatus.COMPLETED, ActorType.SYSTEM, None, by_its_run=True)
    parts = await give_back(db, order, back, seat.return_why, None, because=run.name) if back else None
    await say_what_was_balance(db, order, parts or Parts(0, 0, 0))
    return await _settlement.settle_completion(db, order), parts


async def give_back(db: AsyncSession, order: Order, amount: int, why: str, admin: User | None, *, because: str | None = None) -> Parts:
    """A part of what a seat cost goes back to its customer: its price goes down, the balance is theirs again at once, and the gold
    waits for the receipt of every refund (Order.refund). The shares of the boosters stay as they were saved. The order is locked, and
    whoever calls this commits."""
    from app.routers.orders import _settlement  # it imports what imports this module

    seat = await _seat_of(db, order)
    parts = parts_of(amount, gold=order.total_gold, loyalty=order.loyalty_balance_used or 0, affiliate=order.affiliate_balance_used or 0)
    order.total_gold -= parts.gold
    order.loyalty_balance_used = (order.loyalty_balance_used or 0) - parts.loyalty
    order.affiliate_balance_used = (order.affiliate_balance_used or 0) - parts.affiliate
    await _settlement.give_balance_back(db, order, admin, because, affiliate=parts.affiliate, loyalty=parts.loyalty)
    if seat.returned:
        seat.return_why = f"{seat.return_why}. {why}"
    else:
        seat.return_why = why
    seat.returned += amount
    await log_order_event(db, AuditAction.RAID_SEAT_RETURNED, order, admin, details={
        "gold": parts.gold, "loyalty_balance": parts.loyalty, "affiliate_balance": parts.affiliate, "why": why,
        **({} if admin else {"reason": because}),
    })
    return parts


BY_A_DISPUTE = "A dispute decided it"


async def decide_return(db: AsyncSession, order: Order, amount: int, admin: User) -> Parts | None:
    """A dispute decides that a part of a seat goes back, and there is as much (dispute_refunds.split). Once the seat is closed it goes back
    now, and until then it waits for that: None, and it fills its line when an admin closes the run. The order is locked, and whoever calls
    this commits."""
    if order.status == OrderStatus.COMPLETED:
        return await give_back(db, order, amount, BY_A_DISPUTE, admin)
    if order.status == OrderStatus.CANCELLED:
        return Parts(amount, 0, 0)  # it went back with that: the balance is theirs already, and the gold waits for its receipt
    run, seat = await _lock_its_run(db, order), await _seat_of(db, order)
    seat.to_return, seat.return_why = min((seat.to_return or 0) + amount, order.booster_pay_base), BY_A_DISPUTE
    run.version += 1  # an admin who is closing it reads this first
    return None


async def _take_back(db: AsyncSession) -> None:
    """What was half done with a seat is not there any more. A rollback expires every object of the session, and whoever called goes on with
    theirs after this: what was read of each one is read again."""
    known = [(one, [name for name in inspect(one).dict if name in inspect(one).mapper.attrs]) for one in db.identity_map.values()]
    await db.rollback()
    for one, names in known:
        if one in db:  # and not one that was new, and never was saved
            await db.refresh(one, names)


async def follow_run(db: AsyncSession, run_id: uuid.UUID, tasks: BackgroundTasks) -> None:
    """What a run did to its seats, each one on its own: after the commit of every change, and again each minute for what was left half way.
    Doing it again changes nothing. One that fails does not stop the others, and the next pass looks at it again.

    All of them are read at once, and only the ones with something to do are locked and looked at again: with sixty who want a seat, a payment
    changes nothing for most of them. Whoever changes one meanwhile comes here too, after their commit."""
    from app.routers.orders._settlement import announce_end

    run, seats = await _read_run(db, run_id), await _seats_behind(db, run_id)
    people = (await people_in(db, [run]))[run_id]
    out, is_told, to_give_back = [], False, []
    behind = [seat.id for seat in seats if _has_to_follow(run, people, seat)]
    for order_id in behind:
        try:
            if followed := await _follow(db, order_id):
                order = followed.order
                out.append(order.customer_id)
                if order.gold_to_give_back:
                    to_give_back.append(order.id)
                if order.status != OrderStatus.IN_PROGRESS:
                    await announce_end(db, order, tasks, followed.earned, by_its_run=True, back=followed.back)
        except Exception:
            await _take_back(db)
            logger.error("A seat could not follow its run: %s", order_id, exc_info=True)
    try:
        if to_give_back:  # one notice for all of them, for who pays
            await raid_notices.tell_gold_to_give_back(db, to_give_back, tasks)
        if behind:  # one that had paid a part held a seat until now
            run, seats = await _read_run(db, run_id), await _seats_behind(db, run_id)
            people = (await people_in(db, [run]))[run_id]
        for order_id in [seat.id for seat in seats if _has_something_to_hear(run, people, seat)]:
            is_told |= await _tell_if_they_wait(db, order_id, tasks)
        is_told |= await _tell_it_is_over(db, run_id, tasks)
        if out or is_told:  # their pages show it, and whoever is out is not found in the run any more
            people = await db.scalars(select(User).where(User.id.in_(out)))
            await raid_notices.refresh_pages(db, await _read_run(db, run_id), list(people))
    except Exception:
        await _take_back(db)
        logger.error("Could not tell the customers of a run how it is: %s", run_id, exc_info=True)


async def _tell_it_is_over(db: AsyncSession, run_id: uuid.UUID, tasks: BackgroundTasks) -> bool:
    """Once every seat of a run is closed, whoever finished it hears what they earn, and who pays hears it once for all of them. It is
    written down before anybody hears it. True if it was now."""
    run = await db.scalar(
        select(RaidRun).where(RaidRun.id == run_id, RaidRun.status == "completed", ~RaidRun.told.contains([IS_OVER])).options(*WITH_ITS_RAID)
        .with_for_update(of=RaidRun, skip_locked=True).execution_options(populate_existing=True)
    )
    if run is None or await db.scalar(select(Order.id).where(Order.raid_run_id == run_id, Order.status.in_(NOT_CLOSED)).limit(1)):
        await db.commit()
        return False
    run.told = [*run.told, IS_OVER]
    await db.commit()
    await raid_notices.tell_it_is_over(db, run, tasks)
    return True


async def _tell_if_they_wait(db: AsyncSession, order_id: uuid.UUID, tasks: BackgroundTasks) -> bool:
    """Somebody else says that they paid for the last one: who has not paid it all does not send the gold for nothing, and no time runs for
    them. If it is free again, they have the whole time from then. Each change is said once: True if it was now."""
    order = await db.scalar(
        select(Order).where(Order.id == order_id, Order.status == OrderStatus.PENDING).with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    run = await db.scalar(
        select(RaidRun).where(RaidRun.id == order.raid_run_id, RaidRun.status == "scheduled").options(*WITH_ITS_RAID)
        .execution_options(populate_existing=True)
    ) if order and order.payment_submitted_at is None else None
    if run is None or _is_closed(run):
        await db.commit()
        return False
    seat = await _seat_of(db, order)
    waits = _has_to_wait(run, (await people_in(db, [run]))[run.id], order, _bought(run, seat))
    if waits == seat.told_to_wait:
        await db.commit()
        return False
    seat.told_to_wait = waits
    if not waits:
        restart_period(order)
    await db.commit()
    await raid_notices.tell_to_wait(db, run, order, waits, tasks)
    return True


async def why_not_send_it_again(db: AsyncSession, order: Order) -> str | None:
    """An admin did not find the gold of this seat: why its customer does not send it now. None: they do. What happens with the order after
    that is told on its own (seat_changed), and says the same."""
    run = await _read_run(db, order.raid_run_id)
    if _is_closed(run):
        what_now = "an admin decides about the gold that arrived" if order.gold_paid else "this seat is cancelled"
        return f"The sales of {run.name} are closed, so do not send it now: {what_now}."
    people, bought = (await people_in(db, [run]))[run.id], _bought(run, await _seat_of(db, order))
    if taken := _is_taken(run, people, bought):
        return f"Do not send it again: {taken}, so this order is cancelled."
    if _has_to_wait(run, people, order, bought):
        return "Do not send it again yet: somebody else says that they paid for the last one. You will read here if it is free."
    return None


async def follow_runs(db: AsyncSession) -> None:
    """The pass of each minute: every run with a seat that has not followed it, or that nobody has paid, and the ones that are closed and
    whose boosters have not heard it."""
    ids = {
        *await db.scalars(select(Order.raid_run_id).join(RaidRun, RaidRun.id == Order.raid_run_id).where(_behind())),
        *await db.scalars(select(RaidRun.id).where(RaidRun.status == "completed", ~RaidRun.told.contains([IS_OVER]))),
    }
    await db.commit()
    for run_id in ids:
        tasks = BackgroundTasks()
        await follow_run(db, run_id, tasks)
        await db.commit()
        await tasks()


# ------------------------------------------------------------------------------------------- reading a seat


_line, _item, _leader = aliased(RaidRunPrice), aliased(RaidRunPrice), aliased(User)
# Written once: every open page of a run asks it each time that somebody orders or pays, and to write it takes longer than the answer
_SEATS = (
    select(RaidSeat, RaidRun, _line, _item, _leader.discord_username, RaidSignup.character_name, RaidSignup.character_realm)
    .join(Order, Order.id == RaidSeat.order_id).join(RaidRun, RaidRun.id == Order.raid_run_id)
    .join(_line, _line.id == RaidSeat.run_price_id).outerjoin(_item, _item.id == RaidSeat.item_id)
    .outerjoin(_leader, _leader.id == RaidRun.leader_id)
    .outerjoin(RaidSignup, and_(RaidSignup.run_id == RaidRun.id, RaidSignup.booster_id == RaidRun.leader_id))
    .where(RaidSeat.order_id.in_(bindparam("orders", expanding=True))).options(*WITH_ITS_RAID)
)


async def seats_of(
    db: AsyncSession, orders: Sequence[Order], people: dict[uuid.UUID, People] | None = None,
) -> dict[uuid.UUID, SeatOfOrder]:
    """What each of these orders bought, and how its run is. The ones that are no seat are not here. `people`: people_in of their runs, for
    whoever has read it already."""
    orders = {order.id: order for order in orders if order.raid_run_id}
    if not orders:
        return {}
    rows = (await db.execute(_SEATS, {"orders": list(orders)})).all()
    people = people or await people_in(db, list({run.id: run for _, run, *_ in rows}.values()))
    found, now = {}, _utc_now_naive()
    for seat, run, bought, extra, leads, character, realm in rows:
        order, there, lines = orders[seat.order_id], people[run.id], [one for one in (bought, extra) if one]
        waits, comes = order.status == OrderStatus.PENDING, run.status == "scheduled"
        taken = how_it_is(run) if not comes else _is_taken(run, there, lines)
        pays, hold = waits and order.payment_submitted_at is None and not _is_closed(run), _has_to_wait(run, there, order, lines)
        found[order.id] = SeatOfOrder(
            run_number=run.number, run_name=run.name, run_status=run.status, raid=run.service.name, start_at=run.start_at,
            estimated_minutes=run.service.estimated_minutes, cancel_until=run.cancel_until, sales_close_at=run.sales_close_at,
            seat=bought.name, description=bought.description, item=extra.name if extra else None,
            item_description=extra.description if extra else None, leader=leads, leader_character=f"{character}-{realm}" if character else None,
            gets_in=how_they_get_in(run, there.leads, order.faction) if order.status in LIVE else None,
            can_cancel=waits or order.status == OrderStatus.CONFIRMED and comes and run.cancel_until > now,
            can_say_absent=order.status == OrderStatus.CONFIRMED and comes and run.cancel_until <= now and not seat.is_absent,
            is_absent=seat.is_absent, can_pay=pays and not hold, hold=pays and hold,
            no_seat_left=f"No seat left: {taken}" if waits and _is_sent(order) and taken else None,
            **({
                "bosses_killed": run.bosses_killed, "bosses_total": run.bosses_total, "item_result": seat.item_result,
                "objection": seat.objection, "can_object": can_object(run, seat),
            } if run.report_version and order.status in TAKES_A_SEAT else {}),
            returned=seat.returned, return_why=seat.return_why if seat.returned else "",
            can_review=order.status == OrderStatus.COMPLETED and not seat.is_absent,
        )
    return found


async def say_which_seat(db: AsyncSession, *answers: tuple[Order, BaseModel]) -> None:
    """Write in each answer what its order bought in a run, if it is a seat."""
    found = await seats_of(db, [order for order, _ in answers])
    for order, answer in answers:
        answer.seat = found.get(order.id)


async def seat_page(db: AsyncSession, number: int, who: User | None) -> SeatPage:
    """A run for whoever wants a seat in it, or has one. `who`: None if they have no account yet."""
    refuse_suspended(who)
    run = await run_of_number(db, number)
    people = await people_in(db, [run])
    shown, = await as_public(db, [run], people)
    order, seat = await _seat_in(db, run, who) if who else None, None
    if order:
        seat = MySeat(
            **(await seats_of(db, [order], people))[order.id].model_dump(), order_id=order.id, order_number=order.order_number, status=order.status,
            character_name=order.character_name, character_realm=order.character_realm, character_class=order.character_class,
            total_gold=order.total_gold, gold_paid=order.gold_paid or 0, balance_used=order.balance_used,
            affiliate_balance_used=order.affiliate_balance_used or 0,
            is_sent=order.status == OrderStatus.PENDING and order.payment_submitted_at is not None,
            pay_before=order.pay_before, is_back=not order.refund or order.refund["status"] == "refunded",
        )
    return SeatPage(run=PublicRun(**shown), cannot_buy=await why_not_buy(db, run, who, people[run.id], order), seat=seat)
