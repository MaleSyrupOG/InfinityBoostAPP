"""What each one is told of an order: once, after the commit, and the same whoever did it and from wherever.

announce_status and announce_team are in team_sync.py, and announce_end in routers/orders/_settlement.py. The table of who
hears what is in docs/superpowers/specs/2026-12-26-coherencia-bot-design.md, and tests/test_who_hears.py goes through it.
Discord hears it after the answer, which does not wait for it. No notice says which admin did something, except the
invitation to a team, which says who invites (tell_invited).
"""
import asyncio
import logging
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.customer_experience import STEP_INFO
from app.models.notification import NotificationType
from app.models.operations import Dispute
from app.models.order import FORMER_BOOSTER_STATUSES, Order, OrderBooster, OrderBoosterStatus, OrderStatus
from app.models.service import Service
from app.models.transaction import Transaction
from app.models.user import User
from app.permissions import MANAGE_ORDERS
from app.services.admin_notices import Discord, tell_admins
from app.services.assembly_service import IN_TEAM
from app.services.bot_webhook import has_bot, tell_bot, tell_ticket
from app.services.notification_service import (
    in_the_bell, notify_booster_assigned, notify_person, order_page, send_discord_notification,
)
from app.services.payment_deadline import waits_for_receiver
from app.services.team_sync import MY_ORDERS, announce_status, tell, tell_customer
from app.websocket import OWED, QUEUE, STAFF_ROLES, manager
from app.wording import lasted, percent, time_mark

logger = logging.getLogger(__name__)

# Seconds that a bot that did not answer in time has to end what it was doing: it goes on when nobody waits for it.
LATE_TICKET = 15


async def _name_of(db: AsyncSession, order: Order) -> str:
    return order.sold_as(await db.get(Service, order.service_id) if order.service_id else None)


async def everybody_in(db: AsyncSession, order_id: UUID) -> list[str]:
    """Whoever an order is of, for what their pages read of their own when it changes: its customer, its advertiser, its booster, and everybody who
    has a place in it or had one. Of the ones who had it, only who works here still: the others cannot open it. Their Discord ids.

    Ask it before the commit of the change. Nobody is told before it is saved, and to tell it then needs no connection, which can be one that
    does not come: what was saved has to be heard."""
    of_it = select(func.unnest(array([Order.customer_id, Order.advertiser_id, Order.booster_id]))).where(Order.id == order_id)
    its = aliased(User)
    places = select(OrderBooster.booster_id).join(its, its.id == OrderBooster.booster_id).where(OrderBooster.order_id == order_id, or_(
        OrderBooster.status.not_in(FORMER_BOOSTER_STATUSES), *(its.roles.contains([role]) for role in sorted(STAFF_ROLES)),
    ))
    return list(await db.scalars(select(User.discord_id).where(User.id.in_(of_it.union_all(places)))))


async def tell_followers(db: AsyncSession, order: Order, message: dict) -> None:
    """A live message for whoever has the order open: its customer, its boosters, its advertiser and the admins.

    It says only which order it is, and each page reads what it may see.
    """
    team = select(OrderBooster.booster_id).where(
        OrderBooster.order_id == order.id, OrderBooster.status.in_((*IN_TEAM, OrderBoosterStatus.COMPLETED)),
    )
    people = (await db.scalars(select(User.discord_id).where(or_(
        User.id.in_(team), User.id.in_([order.customer_id, order.booster_id, order.advertiser_id]),
    )))).all()
    try:
        await manager.send_to(message, people, audience={"admin"})
    except Exception:
        logger.warning("Could not refresh the pages of %s", order.order_number, exc_info=True)


# ------------------------------------------------------------------------------------------------ its booster


async def announce_booster(
    db: AsyncSession, order: Order, tasks: BackgroundTasks, booster: User, former: User | None = None,
) -> None:
    """An admin named the booster of an order, or gave it to another one. The customer, the booster and whoever had it hear
    it, and its ticket follows."""
    number, name = order.order_number, await _name_of(db, order)
    now = {
        OrderStatus.IN_PROGRESS: "It is in progress: follow it in My Orders.",
        OrderStatus.PENDING: "It starts when it is paid.",
    }.get(order.status, "")
    await tell_customer(db, order, notify_booster_assigned(db, order, booster.discord_username, tasks))
    await tell(
        db, order, booster, "New Order Assigned", f"You've been assigned to order {number} ({name}). {now}".strip(),
        MY_ORDERS, tasks=tasks, status="assigned",
    )
    if former:
        await tell(
            db, order, former, "Order Reassigned",
            f"Order {number} was given to another booster, so you are not paid for it.", MY_ORDERS,
            kind=NotificationType.PROGRESS_UPDATE, tasks=tasks, status="reassigned",
        )
        try:  # the order leaves their lists, and with it the pop-up that asked them to accept it
            await manager.send_personal({"type": "order_update", "data": {
                "id": str(order.id), "order_number": number, "status": order.status.value, "reassigned": True,
            }}, former.discord_id)
        except Exception:
            logger.warning("Could not refresh the pages of who had %s", number, exc_info=True)
    tasks.add_task(tell_ticket, number, booster.discord_id, former.discord_id if former else None)
    await db.commit()


# ------------------------------------------------------------------------------------------------ its payment


async def announce_payment(
    db: AsyncSession, order: Order, before: OrderStatus, gold: int, tasks: BackgroundTasks, *, not_to: bool = False,
) -> None:
    """An admin wrote down gold of the customer. If it completes the payment, that is what they hear (announce_status), and if the
    order is cancelled, that it comes back. `not_to`: it was their advertiser who collected it until now."""
    if order.status != before:
        await announce_status(db, order, before, tasks)
        return
    if order.gold_to_give_back:
        why = "which is cancelled" if order.status == OrderStatus.CANCELLED else "whose run is over"
        await notify_person(
            db, await db.get(User, order.customer_id), NotificationType.PAYMENT_RECEIVED, "Your Gold Will Be Returned",
            f"{gold:,}g arrived for order {order.order_number}, {why}. An admin will give it back to you in the game, with "
            "a code to confirm that you have it.",
            tasks, order=order, url=order_page(order.order_number),
        )
        people = await everybody_in(db, order.id)
        await db.commit()
        try:  # its open page shows how the refund goes, and an order that ended reads nothing by itself
            await manager.notify_order_update(
                {"order_id": str(order.id), "order_number": order.order_number}, str(order.customer_id), lists=[QUEUE, OWED], people=people,
            )
        except Exception:
            logger.warning("Could not refresh the pages of %s", order.order_number, exc_info=True)
        return
    left = order.total_gold - (order.gold_paid or 0)
    await notify_person(
        db, await db.get(User, order.customer_id), NotificationType.PAYMENT_RECEIVED, "Payment Received",
        f"We received {gold:,}g for order {order.order_number}. "
        + (f"{left:,}g of {order.total_gold:,}g is left to pay." if left > 0 else "It is paid in full.")
        + (f" Pay the rest to {await _an_admin(db, order)}." if not_to and left > 0 else ""),
        tasks, order=order, url=order_page(order.order_number),
    )
    await _others_of_its_run(db, order, tasks)


async def _others_of_its_run(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """Gold that was sent for a seat, or that did not arrive, changes what the others can buy and pay in its run."""
    if order.raid_run_id:
        from app.services.raid_seats import seat_changed  # it imports what imports this module

        await seat_changed(db, order, tasks)


async def _an_admin(db: AsyncSession, order: Order) -> str:
    """Whom a customer pays when it was their advertiser until now, and not any more."""
    receiver = f"{order.pay_to_character}-{order.pay_to_realm}" if order.pay_to_character else "the character that an admin tells you"
    return f"{receiver}, and not to {(await db.get(User, order.advertiser_id)).discord_username}"


async def announce_refused_payment(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """An admin did not find the payment that the customer marked as sent: they have the whole time again."""
    from app.services.raid_seats import why_not_send_it_again  # it imports what imports this module

    if order.raid_run_id and (why := await why_not_send_it_again(db, order)):
        todo = why
    elif waits_for_receiver(order):
        todo = "An admin will tell you which character receives the gold. Send it then, and press I Sent the Gold again."
    else:
        due = f" before {time_mark(order.pay_before)}" if order.pay_before else ""
        to = f" to {order.pay_to_character}-{order.pay_to_realm}" if order.was_collected and order.pay_to_character else ""
        todo = f"Send it{to} and press I Sent the Gold again{due}."
    await notify_person(
        db, await db.get(User, order.customer_id), NotificationType.PROGRESS_UPDATE, "Payment Not Confirmed",
        f"We could not confirm your payment for order {order.order_number}: {order.payment_rejection_reason}. {todo}",
        tasks, order=order, status="payment_rejected", url=order_page(order.order_number),
    )
    await _others_of_its_run(db, order, tasks)


async def announce_submitted_payment(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """The customer says that they paid: the admins who can confirm it hear it, and the payment ticket calls them."""
    number, customer = order.order_number, await db.get(User, order.customer_id)
    left = order.total_gold - (order.gold_paid or 0)
    await tell_admins(
        db, MANAGE_ORDERS, "Payment Marked as Sent",
        f"{customer.discord_username} says that they sent {left:,}g for order {number}. Check it, and confirm or reject the payment.",
        f"/admin/orders/{order.id}", kind=NotificationType.PAYMENT_RECEIVED, order=order, tasks=tasks, discord=Discord.CHANNEL, call=True,
        in_ticket=f"The customer says that they sent {left:,}g for order **{number}**. An admin will check it and answer here.",
    )
    await _others_of_its_run(db, order, tasks)


async def open_payment_ticket(db: AsyncSession, order: Order, service_name: str, *, again: bool = False) -> None:
    """Ask the bot for the payment ticket of an order made on the web. In Discord the bot opens it by itself.

    `again`: an admin sent the order back to wait for its payment. The bot opens one only if it has none open, and knows it.
    """
    customer = await db.get(User, order.customer_id)
    number, before = order.order_number, order.discord_channel_id
    body = {
        "order_number": number, "customer_discord_id": customer.discord_id, "service_name": service_name,
        "total_gold": order.total_gold, "character_name": order.character_name, "character_realm": order.character_realm,
        "region": order.region.value, "verification_code": order.verification_code, "again": again,
    }
    await db.commit()  # it only read: the bot can take seconds, and needs no connection
    if await tell_bot("order-created", body) is not None or not has_bot():
        return
    await asyncio.sleep(LATE_TICKET)
    opened = await db.scalar(select(Order.discord_channel_id).where(Order.id == order.id))
    if opened and opened != before:  # what it had can be the ticket of its booster
        await db.commit()
        return
    tasks = BackgroundTasks()
    await announce_no_ticket(db, order, tasks, again=again)
    await tasks()


async def announce_no_ticket(db: AsyncSession, order: Order, tasks: BackgroundTasks, *, again: bool = False) -> None:
    """The bot did not open the payment ticket of an order, so the customer does not know where to pay: the admins hear it, and
    so does the advertiser who booked it.

    `again`: the order waits for its payment again, and it can have had that ticket open all the time. Only the bot knows, and it
    did not answer.
    """
    customer = await db.get(User, order.customer_id)
    advertiser = await db.get(User, order.advertiser_id) if order.advertiser_id else None
    title = "Check the Payment Ticket" if again else "No Payment Ticket"
    message = (
        f"Discord did not answer about the payment ticket of order {order.order_number}, which waits for its payment again. See if "
        f"it is open: without it, {customer.discord_username} does not know where to pay."
        if again else
        f"Discord did not open the payment ticket of order {order.order_number}: talk to {customer.discord_username}, who does "
        "not know where to pay."
    ) + " They may not be in the server, its category may be full (Discord takes 50 channels in each one), or the bot may be off or without permission."
    await tell_admins(
        db, MANAGE_ORDERS, title, message, f"/admin/orders/{order.id}", order=order, tasks=tasks, discord=Discord.CHANNEL, call=True,
    )
    if advertiser:
        if order.advertiser_collects and order.pay_to_character:
            message = (
                f"Discord did not open the payment ticket of order {order.order_number}: tell {customer.discord_username} to pay "
                f"{order.total_gold - (order.gold_paid or 0):,}g to {order.pay_to_character}-{order.pay_to_realm}. The steps are on the page "
                "of their order."
            )
        await tell(
            db, order, advertiser, title, message, "/advertiser/orders", kind=NotificationType.PROGRESS_UPDATE,
            tasks=tasks, status="no_ticket",
        )
    await db.commit()


async def announce_no_order_ticket(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """The bot could not open the ticket of an order for its booster, and another try would end the same: the admins hear it."""
    customer, booster = await db.get(User, order.customer_id), await db.get(User, order.booster_id)
    await tell_admins(
        db, MANAGE_ORDERS, "No Order Ticket",
        f"Discord did not let the bot open the ticket of order {order.order_number}: {customer.discord_username} and "
        f"{booster.discord_username} have nowhere to talk. Its category may be full (Discord takes 50 channels in each one) or "
        "deleted, or the bot may be without permission. When that is solved it opens by itself, in some minutes.",
        f"/admin/orders/{order.id}", order=order, tasks=tasks, discord=Discord.CHANNEL, call=True,
    )


async def announce_no_dispute_ticket(
    db: AsyncSession, order: Order, who: User, dispute: Dispute, tasks: BackgroundTasks,
) -> None:
    """Somebody opened a dispute and has no channel, which is what calls the admins: they hear it here."""
    customer = await db.get(User, order.customer_id)
    for_them = f" for {customer.discord_username}" if who.id != customer.id else ""
    await tell_admins(
        db, MANAGE_ORDERS, "No Dispute Ticket",
        f"{who.discord_username} opened a dispute{for_them} about order {order.order_number}: {dispute.subject}. Discord did not open its ticket, or did "
        "not answer, so talk to them. Its category may be full (Discord takes 50 channels in each one), or the bot may be off or "
        "without permission.",
        f"/admin/orders/disputes?dispute={dispute.id}", order=order, tasks=tasks, discord=Discord.CHANNEL, call=True,
    )


async def announce_dispute_for_them(db: AsyncSession, order: Order, dispute: Dispute, tasks: BackgroundTasks, *, has_ticket: bool) -> None:
    """An admin opened a dispute for the customer of this order: it is one of theirs, and they hear it. Not who did it. In Discord its ticket
    calls them, so they get a message there only if it could not be opened."""
    customer, title, page = await db.get(User, order.customer_id), "Dispute Opened", f"/disputes?dispute={dispute.id}"
    message = f"An admin opened a dispute for you about order {order.order_number}: {dispute.subject}. Read it in My Disputes, where you can " \
        "add pictures or files" + (
            ", and answer in its Discord ticket." if has_ticket else ". Its Discord ticket could not be opened, so an admin will write to you.")
    await in_the_bell(db, customer, NotificationType.PROGRESS_UPDATE, title, message, order=order, url=page)
    if not has_ticket:
        tasks.add_task(
            send_discord_notification, discord_id=customer.discord_id, title=title, message=message, order_number=order.order_number,
            status=NotificationType.PROGRESS_UPDATE.value, url=page,
        )


# --------------------------------------------------------------------------------------------- how it goes


async def announce_stage(db: AsyncSession, order: Order, by: User, tasks: BackgroundTasks) -> None:
    """An order moved to another stage: the customer reads it in Discord, and so does its ticket."""
    step = STEP_INFO[order.current_step.value]
    customer, booster = await db.get(User, order.customer_id), await db.get(User, order.booster_id) if order.booster_id else None
    body = {
        "customer_discord_id": customer.discord_id, "order_number": order.order_number,
        "service_name": await _name_of(db, order), "step_name": step["name"],
        "step_description": step["description"], "step_order": step["order"], "total_steps": len(STEP_INFO),
        "booster_name": booster.discord_username if booster else None, "channel_id": order.discord_channel_id,
        # None: an admin moved it, and which one is only in the history of the admins
        "moved_by": booster.discord_username if booster and by.id == booster.id else None,
    }
    await db.commit()
    tasks.add_task(tell_bot, "tracking-update", body)


async def announce_ready(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """An order is at its last stage: the admins who can complete it hear it, with its booster also if an admin moved it."""
    booster = await db.get(User, order.booster_id) if order.booster_id else None
    await tell_admins(
        db, MANAGE_ORDERS, "Order Ready for Completion",
        f"Order {order.order_number} ({await _name_of(db, order)}) is ready to be marked complete. Booster: "
        f"{booster.discord_username if booster else 'Unknown'}",
        f"/admin/orders/{order.id}", kind=NotificationType.ORDER_READY_FOR_COMPLETION, order=order, tasks=tasks, discord=Discord.CHANNEL,
        call=True,
    )


def how_late(order: Order, late: dict) -> tuple[str, str, str | None]:
    """What is said of an order that is late, or almost: its title, what the admins read and what its booster does. The bell, the pop-up of the
    admins and Discord write this. `late` is one of the breaches of check_order_sla. None: nobody has the order."""
    title = f"Order {order.order_number} Is {'Late' if late['status'] == 'breached' else 'Almost Late'}"
    took, limit = lasted(late["elapsed_minutes"]), lasted(late["expected_minutes"])
    if late["type"] == "assignment":
        return title, f"Nobody has taken it after {took}, and the limit is {limit}.", None
    if late["type"] == "start":
        says = f"has not started it after {took}, and the limit is {limit}."
        return title, f"{order.booster.discord_username if order.booster else 'Its booster'} {says}", f"You {says.replace('has', 'have', 1)}"
    says = f"It has taken {took}, and it was going to take {limit}."
    return title, says, says


async def announce_progress(db: AsyncSession, order: Order, message: str, done: int | None, tasks: BackgroundTasks) -> None:
    """A booster wrote how the order goes: the customer hears it, and the pages that show the order read it again."""
    await notify_person(
        db, await db.get(User, order.customer_id), NotificationType.PROGRESS_UPDATE, "Progress Update",
        f"Order {order.order_number}: {message}" + (f" ({percent(done)})" if done is not None else ""),
        tasks, order=order, url=order_page(order.order_number),
    )
    await tell_followers(db, order, {"type": "progress_update", "data": {"order_id": str(order.id)}})
    await db.commit()


# ------------------------------------------------------------------------------------------ a payout by hand


async def announce_payout_by_hand(db: AsyncSession, order: Order, paid: Transaction, tasks: BackgroundTasks) -> None:
    """An admin wrote down that they paid the booster of an order from before the payouts with a code."""
    who = paid.booster_id or order.booster_id
    booster = await db.get(User, who) if who else None
    if booster:
        body = {
            "booster_discord_id": booster.discord_id, "order_number": order.order_number, "gold_amount": paid.gold_amount,
            "character_received": paid.character_received, "realm_received": paid.realm_received, "service_name": await _name_of(db, order),
        }
        tasks.add_task(tell_bot, "booster-payout", body)
    await db.commit()
