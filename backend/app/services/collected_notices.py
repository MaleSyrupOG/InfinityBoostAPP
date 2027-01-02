"""What each one hears of the gold that an advertiser collects: once, after the commit, and the same whoever did it and from wherever.

The customer hears where their gold is, and never what the advertiser keeps. The advertiser hears what to hand over, to whom, with
which code and until when. The admins of the payments hear only what they can do something about, and in their channel: the customer
reads the ticket of the order. The table is in docs/superpowers/specs/2026-12-26-coherencia-bot-design.md. The rules of that gold are
in collected_orders.py.
"""
import logging
from typing import Iterable, Sequence
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advertiser_payment import AdvertiserPayment
from app.models.booster_payment import BoosterPayment
from app.models.notification import NotificationType
from app.models.order import Faction, HandOverState, Order, OrderStatus, Region
from app.models.service import Service
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS
from app.schemas.order import HandOver, PayTo
from app.services.admin_notices import Discord, tell_admins
from app.services.bot_webhook import TICKET_RETRIES, tell_bot
from app.services.collected_orders import (
    HAND_OVERS, Decided, Moved, collecting_character, hand_over_of, hand_overs, named, pay_back_to, why_they_cannot_collect,
)
from app.services.commission_service import advertiser_totals, kept_of
from app.services.gold_receivers import place
from app.services.notification_service import notify_person, order_page
from app.services.order_notices import announce_refused_payment, everybody_in, open_payment_ticket
from app.services.push_service import push_soon
from app.services.team_sync import announce_status, announce_team, notify_team
from app.websocket import OWED, QUEUE, manager
from app.wording import time_mark

logger = logging.getLogger(__name__)

# Where an advertiser reads what they owe, and what they were paid
PAYMENTS = "/advertiser/earnings"
INFO, GOLD = NotificationType.PROGRESS_UPDATE, NotificationType.PAYMENT_RECEIVED


async def _refresh(order: Order, lists: Iterable[str] | None = None, people: Iterable[str] = ()) -> None:
    """The open pages that show the order read it again: the ones of its customer, its advertiser and the admins. `lists`: the ones of everybody
    that it changes, if that is known, and then `people` is everybody_in (notify_order_update)."""
    try:
        await manager.notify_order_update(
            {"order_id": str(order.id), "order_number": order.order_number}, str(order.customer_id), lists=lists, people=people,
        )
    except Exception:
        logger.warning("Could not refresh the pages of %s", order.order_number, exc_info=True)


async def _tell(
    db: AsyncSession, order: Order, who: User, title: str, message: str, tasks: BackgroundTasks, status: str,
    kind: NotificationType = INFO,
) -> None:
    """In the bell, on their phone and in Discord, with the page of the order, where each one reads what to do."""
    number, page, user_id = order.order_number, order_page(order.order_number), who.id
    await notify_person(db, who, kind, title, message, tasks, order=order, status=status, url=page)
    push_soon(user_id=user_id, title=title, body=message, url=page, tag=f"gold-{number}")


def _in_the_ticket(order: Order, tasks: BackgroundTasks, not_to: str | None = None) -> None:
    """The ticket where it is paid says how its payment is now, without calling the admins: the bot reads it. `not_to`: whom it said
    until now."""
    if order.discord_channel_id:
        body = {"order_number": order.order_number, **({"not_to": not_to} if not_to else {})}
        tasks.add_task(tell_bot, "payment-details", body, again_after=TICKET_RETRIES)


async def _people(db: AsyncSession, order: Order) -> tuple[User, User]:
    return await db.get(User, order.customer_id), await db.get(User, order.advertiser_id)


def _to_whom(to: PayTo | None, code: str | None) -> str:
    if not to:
        return "An admin will tell you which character receives it."
    return f"Trade it to {named(to)} ({place(to.region, to.faction)}) and whisper the code {code}, or mail it with the code as the subject."


def what_to_hand_over(order: HandOver) -> str:
    """What an advertiser who has the gold does with it."""
    by = "now: it was due on" if order.is_late else "before"
    if order.is_cancelled:
        kept = f" If you keep your {order.commission:,}g, you owe them, and they come off your next commissions." if order.commission else ""
        what = "the other" if order.arrived else "all"
        return (
            f"It was cancelled, so its customer gets everything back. Hand over {what} {order.left:,}g {by} {time_mark(order.before)}. "
            f"{_to_whom(order.to, order.code)}{kept}"
        )
    keep = f" You keep {order.keep:,}g: it is your commission." if order.keep else ""
    return f"Hand over {order.left:,}g {by} {time_mark(order.before)}. {_to_whom(order.to, order.code)}{keep}"


def is_being_checked(order: HandOver) -> str:
    """They said that they handed over the gold of an order that is cancelled: they do not send all of it again."""
    kept = f" If you kept your {order.commission:,}g, hand them over too, or you owe them and they come off your next commissions." \
        if order.commission else ""
    return f"It was cancelled, so there is no commission. An admin is checking what you handed over.{kept}"


def what_was_kept(order: HandOver) -> str:
    """How an order whose hand-over is complete stands for its advertiser."""
    if order.is_cancelled:
        kept = f" The {order.kept:,}g that you kept count as gold that was already paid to you." if order.kept else ""
        return f"It was cancelled, and its customer gets everything back.{kept}"
    if not order.kept:
        return f"Your commission of {order.keep:,}g is paid to you when the order is completed."
    if order.kept >= order.keep:
        return f"Your commission of {order.keep:,}g is paid: you kept it."
    return f"You kept {order.kept:,}g of your commission, and the other {order.keep - order.kept:,}g is paid to you when the order is completed."


def what_they_owe(owes: int, to: PayTo | None) -> str:
    where = f"trade or mail it to {named(to)}, and tell an admin" if to else "ask an admin which character receives it"
    return f"You owe {owes:,}g in all. It comes off your next commissions. To pay it back now, {where}."


# ------------------------------------------------------------------------------------------------ who may collect


async def announce_permission(
    db: AsyncSession, owner: User | None, region: Region, faction: Faction, before: str | None, tasks: BackgroundTasks,
) -> None:
    """The characters of an advertiser changed. They hear it if their customers pay somebody else now. `before`: whom they paid."""
    now = await collecting_character(db, owner, region, faction)
    if owner is None or now == before or why_they_cannot_collect(owner):
        await db.commit()
        return
    where = place(region, faction)
    if now:
        title, status = "You Can Collect Gold", "can_collect"
        message = (
            f"You can collect the gold of the orders that you book for {where}, with {now}. Say it when you book one: your customer pays "
            "you, you keep your commission, and you hand over the rest to an admin within 24 hours. The order starts then."
        )
    else:
        title, status = "You Cannot Collect Gold Now", "cannot_collect"
        message = (
            f"An admin took {before} off the characters that collect the gold of {where}. Your customers there pay an admin now, and "
            "your commission is paid when the order is completed. Hand over the gold that you have already."
        )
    await notify_person(db, owner, INFO, title, message, tasks, status=status, url="/advertiser/create")
    await db.commit()


async def announce_moved(db: AsyncSession, moved: list[Moved], tasks: BackgroundTasks) -> None:
    """The orders that nobody has paid are paid to an admin now. Somebody can have paid them a moment before without saying it.

    They are saved and no other pass finds them again, so one that fails does not stop the others."""
    for one in moved:
        try:
            await _announce_moved(db, await db.get(Order, one.order_id, populate_existing=True), one.before, tasks)
            await db.commit()
        except Exception:
            await db.rollback()
            logger.error("Could not tell that an admin collects %s now", one.order_id, exc_info=True)


async def _announce_moved(db: AsyncSession, order: Order, before: PayTo | None, tasks: BackgroundTasks) -> None:
    number = order.order_number
    customer, advertiser = await _people(db, order)
    former, now = named(before) or advertiser.discord_username, order.pay_to and named(PayTo(**order.pay_to))
    paid = f"If you had already paid {advertiser.discord_username}, do not pay again: say it on the page of your order."
    await _tell(
        db, order, customer, "Another Character Receives Your Gold",
        f"Order {number} is paid to {now} now, and not to {former}. {paid}" if now else
        f"Do not pay {former} for order {number}. An admin will tell you which character receives the gold. {paid}",
        tasks, "collect_moved",
    )
    _in_the_ticket(order, tasks, former)
    await _tell_moved(db, order, advertiser, tasks)
    await _refresh(order)


async def _tell_moved(db: AsyncSession, order: Order, advertiser: User, tasks: BackgroundTasks) -> None:
    await _tell(
        db, order, advertiser, "An Admin Collects Your Order",
        f"Do not take the gold of {order.order_number}. Your commission is paid when it is completed.", tasks, "collect_moved",
    )


# --------------------------------------------------------------------------------------- what the two of them say


async def announce_paid_to_advertiser(db: AsyncSession, order: Order, by: User, tasks: BackgroundTasks) -> None:
    """The gold is with its advertiser. Whoever of the two did not say it hears it. No admin has anything to do yet."""
    customer, advertiser = await _people(db, order)
    number, view = order.order_number, await hand_over_of(db, order)
    if by.id == advertiser.id:
        then = f"An admin gives it back to you when {advertiser.discord_username} hands it over." if view.is_cancelled else \
            "It starts when an admin has the gold."
        await _tell(
            db, order, customer, "Your Advertiser Has the Gold",
            f"{advertiser.discord_username} says that you paid them {order.total_gold:,}g for order {number}. {then} If you did not pay "
            "them, tell us with /ticket in Discord.", tasks, "with_advertiser", GOLD,
        )
    else:
        says = f"{customer.discord_username} says that they paid you" if by.id == customer.id else \
            f"An admin wrote down that {customer.discord_username} paid you"
        await _tell(
            db, order, advertiser, "Your Customer Paid",
            f"{says} for order {number}. {what_to_hand_over(view)} If they did not pay you, tell an admin with /ticket in Discord.",
            tasks, "hand_over", GOLD,
        )
        _in_the_ticket(order, tasks)
    people = await everybody_in(db, order.id)
    await db.commit()
    await _refresh(order, [], people)


async def announce_handed_over(
    db: AsyncSession, said: Sequence[tuple[Order, bool]], tasks: BackgroundTasks, *, mailed: dict[UUID, int] | None = None,
) -> None:
    """The advertiser says that they handed over the gold of these orders: an admin of the payments looks for it, and reads all of them in
    one notice. With each one, whether nobody had said before that its customer paid them: then the customer hears that too. `mailed`:
    the gold of each one that the addon sent."""
    orders = [order for order, _ in said]
    _, advertiser = await _people(db, orders[0])
    for order, first in said:
        if first:
            await announce_paid_to_advertiser(db, order, advertiser, tasks)
    views, people = await hand_overs(db, orders), {order.id: await everybody_in(db, order.id) for order in orders}
    gold_of = mailed or {order.id: views[order.id].left for order in orders}
    each = [(order.order_number, gold_of[order.id], f" to {named(to)}" if (to := views[order.id].to) else "") for order in orders]
    how = "mailed" if mailed else "handed over"
    where = " It can take an hour to arrive. Look for it in the mail" if mailed else " Look for it in the trades and in the mail"
    if len(each) == 1:
        (number, gold, to), = each
        what, lines = f"{gold:,}g of order {number}{to}", []
    else:
        what, lines = f"{sum(gold for _, gold, _ in each):,}g of {len(each)} orders", [f"{number}: {gold:,}g{to}" for number, gold, to in each]
    # Without the order, or the bell would open the page of its customer
    await tell_admins(
        db, MANAGE_PAYMENTS, "Hand-over Marked as Sent",
        "\n".join([f"{advertiser.discord_username} says that they {how} {what}.{where}, and write it down in Advertiser Payouts.", *lines]),
        HAND_OVERS, tasks=tasks, discord=Discord.CHANNEL, call=True,
    )
    for order in orders:
        await _refresh(order, [], people[order.id])


async def tell_gold_out_of_place(
    db: AsyncSession, admin: User, name: str, gold: int, why: str, kind: str, tasks: BackgroundTasks,
) -> None:
    """An admin sent the gold of a payout that nobody waited for: somebody has to ask for it back, or to count it in the next one."""
    await tell_admins(
        db, MANAGE_PAYMENTS, "Gold Out of Place",
        f"{admin.discord_username} sent {gold:,}g to {name}, and {why}. Ask for it back, or pay less the next time.",
        f"/admin/payments/{kind}", tasks=tasks, discord=Discord.CHANNEL, call=True,
    )


async def tell_not_to_send(
    db: AsyncSession, opener: User, name: str, payout: AdvertiserPayment | BoosterPayment, kind: str, tasks: BackgroundTasks,
    why: str = "its gold went out already, with another one",
) -> None:
    """The payout that an admin opened is cancelled, and it was not them: the gold of the one before it was on its way, or another admin
    started one in its place. Only whoever opened it can have it in a list of the addon. Their page of the payouts is read again."""
    title, page, user_id, account = "Do Not Send This Payout", f"/admin/payments/{kind}", opener.id, opener.discord_id
    tag = f"payout-{payout.id}"  # of its own: a phone shows only the last one of each tag, and several can be cancelled at once
    message = (
        f"The payout of {payout.amount:,}g to {name} that you opened is cancelled: {why}. If you copied a list for the addon with it, do not "
        "send that list: copy another one."
    )
    await notify_person(db, opener, INFO, title, message, tasks, status="payout_cancelled", url=page)
    push_soon(user_id=user_id, title=title, body=message, url=page, tag=tag)
    await manager.send_personal({"type": "payout_update", "data": {}}, account)


# ------------------------------------------------------------------------------------------ what an admin writes down


async def announce_hand_over(db: AsyncSession, order: Order, before: OrderStatus, gold: int, tasks: BackgroundTasks) -> None:
    """An admin wrote down gold that its advertiser handed over. The customer hears of it once, when all of it is there."""
    _, advertiser = await _people(db, order)
    number, view = order.order_number, await hand_over_of(db, order)
    if view.state != HandOverState.ARRIVED:
        await _tell(
            db, order, advertiser, "Hand-over Received",
            f"An admin has {gold:,}g more of order {number}. {view.left:,}g is left to hand over. {_to_whom(view.to, view.code)}",
            tasks, "hand_over", GOLD,
        )
    else:
        if order.status == OrderStatus.CANCELLED:
            await _tell_refund(db, order, tasks)
        else:
            await announce_status(db, order, before, tasks)
        if not (view.is_cancelled and view.owes):
            await _tell(
                db, order, advertiser, "Hand-over Received", f"An admin has the {view.arrived:,}g of order {number}. {what_was_kept(view)}",
                tasks, "hand_over_received", GOLD,
            )
        else:
            await _tell_debt(db, order, view, tasks, f"An admin has the {view.arrived:,}g. {what_was_kept(view)}")
    people = await everybody_in(db, order.id)
    await db.commit()
    await _refresh(order, [QUEUE, OWED], people)


async def _tell_refund(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    await _tell(
        db, order, await db.get(User, order.customer_id), "Your Gold Will Be Returned",
        f"An admin has your {order.gold_paid:,}g of order {order.order_number}, which is cancelled. They will give it back to you in the "
        "game, with a code to confirm that you have it.", tasks, GOLD.value, GOLD,
    )


async def _tell_debt(db: AsyncSession, order: Order, view: HandOver, tasks: BackgroundTasks, why: str) -> None:
    await _tell(
        db, order, await db.get(User, order.advertiser_id), "You Owe Gold",
        f"Order {order.order_number}: {why} {what_they_owe(view.owes, view.pay_back_to)}", tasks, "owes_gold",
    )


async def announce_lower_commission(db: AsyncSession, order: Order, tasks: BackgroundTasks, gold: int | None = None) -> None:
    """The advertiser of a completed order kept more than its commission: an admin gave gold back to the customer by hand, now (`gold`)
    or before it was completed. Until then what was kept is the commission that they will earn, and nobody owes it."""
    if order.status != OrderStatus.COMPLETED or not order.was_collected or not (await kept_of(db, order.id)):
        return
    view = await hand_over_of(db, order)
    if view.owes and view.kept > view.keep:
        what, now = (f"{gold:,}g", " now") if gold else ("Some of its gold", "")
        await _tell_debt(
            db, order, view, tasks,
            f"{what} went back to its customer, so your commission is {view.keep:,}g{now}, and you had kept {view.kept:,}g.",
        )
    await db.commit()


async def announce_customer_paid_an_admin(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """The advertiser does not collect it any more. The customer hears it with what they paid (order_notices.announce_payment). Of an
    order that is cancelled there is nothing to tell: they know it, and it pays no commission."""
    if order.status == OrderStatus.CANCELLED:
        return
    _, advertiser = await _people(db, order)
    name = advertiser.discord_username
    await _tell_moved(db, order, advertiser, tasks)
    if order.status == OrderStatus.PENDING and order.total_gold > (order.gold_paid or 0):
        _in_the_ticket(order, tasks, name)
    await db.commit()


async def announce_new_price(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """The advertiser of a collected order reads what changes for them. The customer hears the price (notify_price_set)."""
    if not order.advertiser_collects:
        return
    customer, advertiser = await _people(db, order)
    view = await hand_over_of(db, order)
    said = f"The price of order {order.order_number} is {order.total_gold:,}g now."
    left = order.total_gold - (order.gold_paid or 0)
    if view.state == HandOverState.TO_COLLECT:
        todo = f"Collect {view.price:,}g, keep {view.keep:,}g and hand over {view.left:,}g."
    elif left > 0 and order.pay_to:
        todo = f"{customer.discord_username} pays the other {left:,}g to {named(PayTo(**order.pay_to))}. Do not take it."
    elif left > 0:
        todo = f"{customer.discord_username} pays the other {left:,}g to an admin. Do not take it."
    else:
        todo = what_was_kept(view)
    await _tell(db, order, advertiser, "New Price", f"{said} {todo}", tasks, "price_set")
    await db.commit()


# ----------------------------------------------------------------------------------------- what else an admin says


async def announce_decision(db: AsyncSession, order: Order, decided: Decided, reason: str, admin: User, tasks: BackgroundTasks) -> None:
    """After one of the five answers of collected_orders.decide."""
    number = order.order_number
    customer, advertiser = await _people(db, order)
    reason = reason.rstrip(".")
    if decided.what == "paid":
        await announce_paid_to_advertiser(db, order, admin, tasks)
        return
    view = await hand_over_of(db, order)
    if decided.what == "not_arrived":
        await _tell(
            db, order, advertiser, "Hand-over Not Found",
            f"An admin did not find the {view.left:,}g of order {number}: {reason}. {what_to_hand_over(view)}", tasks, "hand_over_problem",
        )
    elif decided.what == "covered":
        await _tell_refund(db, order, tasks)
        await _tell_debt(
            db, order, view, tasks, f"the platform gives its customer the {decided.gold:,}g that you did not hand over: {reason}.",
        )
        await tell_admins(
            db, MANAGE_PAYMENTS, "Refund From the Platform",
            f"{admin.discord_username} gives {decided.gold:,}g of order {number} back to {customer.discord_username} from the gold of the "
            f"platform. {advertiser.discord_username} did not hand it over, and owes it. Why: {reason}.",
            HAND_OVERS, tasks=tasks, discord=Discord.CHANNEL,
        )
    elif decided.what == "not_paid" and view.is_cancelled:
        back = f" The {order.gold_paid:,}g that arrived is given back to you in the game." if order.gold_paid else ""
        await _tell(
            db, order, customer, "Your Order Was Closed",
            f"An admin closed {number}: {reason}.{back} If you paid and do not have your {order.total_gold:,}g back, tell us with /ticket in "
            "Discord.", tasks, "payment_rejected",
        )
        await _tell(
            db, order, advertiser, "Order Closed", f"An admin closed {number}: {reason}. Do not take its gold.", tasks, "hand_over_problem",
        )
    elif decided.what == "not_paid":
        await announce_refused_payment(db, order, tasks)
        # Its ticket says that they had paid, or it was deleted when the order was confirmed: it is asked for again, there or in another
        service = await db.get(Service, order.service_id) if order.service_id else None
        tasks.add_task(open_payment_ticket, db, order, order.sold_as(service), again=True)
        todo = f"If they pay you, say it on the page of the order: collect {view.price:,}g with {named(view.collect_with)}." \
            if view.collect_with else "An admin collects this order now. Do not take its gold."
        await _tell(
            db, order, advertiser, "Payment Not Confirmed",
            f"An admin looked at the payment of order {number}: {reason}. {customer.discord_username} has to pay it again. {todo}",
            tasks, "hand_over_problem",
        )
    elif decided.from_advertiser:
        if decided.before in (OrderStatus.CONFIRMED, OrderStatus.ROLLING):
            await _tell(
                db, order, customer, "Payment Not Confirmed Yet",
                f"Order {number}: an admin corrected what {advertiser.discord_username} handed over. You have nothing to do: your order starts "
                "when the rest arrives.", tasks, "payment_rejected",
            )
            if order.required_boosters > 1 and order.booster_id:
                await announce_team(db, order, "back")
                tasks.add_task(notify_team, number, "back")
        await _tell(
            db, order, advertiser, "Hand-over Corrected",
            f"An admin took off what was written down of order {number}: {reason}. {view.left:,}g is left to hand over. "
            f"{_to_whom(view.to, view.code)}", tasks, "hand_over_problem",
        )
    else:  # all of it was of the customer, and it waits for its payment again
        await announce_status(db, order, decided.before, tasks)
    await db.commit()
    await _refresh(order)


# --------------------------------------------------------------------------------- a cancellation, and the debts


def what_the_customer_gets_back(name: str, has: int, can_say_paid: bool) -> str | None:
    """What the customer of a cancelled order reads after that it is cancelled, on the web and in their email. `name`: its
    advertiser. None: no gold of theirs is with them, or an admin collected it."""
    if has:
        return (
            f"{name} has your {has:,}g. They hand it to an admin, and an admin gives it back to you in the game, with a code to confirm that "
            "you have it. If it takes more than a day, tell us with /ticket in Discord."
        )
    return f"Had you already paid {name}? Say it on the page of your order." if can_say_paid else None


async def announce_cancelled(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """Its advertiser hears that it was cancelled, and what to do with the gold."""
    view, advertiser = await hand_over_of(db, order), await db.get(User, order.advertiser_id)
    if view.state == HandOverState.HANDED_OVER:
        todo = is_being_checked(view)
    elif view.since:
        todo = what_to_hand_over(view)
    elif view.state == HandOverState.ARRIVED:
        todo = " ".join(filter(None, [what_was_kept(view), what_they_owe(view.owes, view.pay_back_to) if view.owes else None]))
    else:
        todo = "It was cancelled. Do not take its gold."
    await _tell(
        db, order, advertiser, "Order Cancelled", f"Order {order.order_number}: {todo}", tasks, OrderStatus.CANCELLED.value,
        NotificationType.ORDER_CANCELLED,
    )
    await db.commit()


async def announce_paid_back(
    db: AsyncSession, advertiser: User, gold: int, tasks: BackgroundTasks, later: int = 0, orders: Sequence[str] = (),
) -> None:
    """An admin wrote down that they paid gold back. `later`: how much of it they had kept of `orders`, which go on."""
    totals = await advertiser_totals(db, advertiser)
    if totals["owes"]:
        now = what_they_owe(totals["owes"], await pay_back_to(db, advertiser.id))
    else:
        now = "You owe nothing now." + (f" {totals['unpaid']:,}g of your commissions is left to pay to you." if totals["unpaid"] else "")
    if later:
        *others, last = orders
        which, when_ = (f"{', '.join(others)} and {last}", "they are") if others else (last, "it is")
        now += f" The {later:,}g that you had kept of {which} is paid to you when {when_} completed."
    await notify_person(
        db, advertiser, GOLD, "Gold Paid Back", f"An admin has the {gold:,}g that you paid back. {now}", tasks, status="hand_over_received",
        url=PAYMENTS,
    )
    await db.commit()


async def remind_late(db: AsyncSession, late: list[tuple[Order, HandOver]], tasks: BackgroundTasks) -> None:
    """Once a day, with the reminder of the admins: whoever has not said that they handed over the gold of a customer."""
    for order, view in late:
        says = "" if not view.only_customer_says else \
            f" {view.customer} says that they paid you. If they did not, tell an admin with /ticket in Discord."
        await _tell(
            db, order, await db.get(User, order.advertiser_id), "Hand Over the Gold", f"Order {order.order_number}: {what_to_hand_over(view)}{says}",
            tasks, "hand_over",
        )
    await db.commit()
