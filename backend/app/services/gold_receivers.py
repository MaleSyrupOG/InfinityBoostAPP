"""Which character receives the gold of an order, and who hears that the list changed.

An order keeps the first one that its customer was shown (Order.pay_to): a change in the list is for the next orders, or
somebody would pay the old one without knowing. A new order gets it when it is saved (models/gold_receiver.py). If its
region and faction have none, its customer waits for an admin in the ticket, and it gets the first one that there is. The admins
who can write one hear it when the hour of a scheduled order comes and it still waits.
"""
import logging

from fastapi import BackgroundTasks
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.gold_receiver import OF_THE_PLATFORM, GoldReceiver, first_on, waits_for_gold
from app.models.order import Faction, Order, OrderStatus, Region, _utc_now_naive
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS
from app.services.admin_notices import Discord, tell_admins
from app.services.bot_webhook import TICKET_RETRIES, tell_bot
from app.services.payment_deadline import restart_period
from app.websocket import manager
from app.wording import time_mark

logger = logging.getLogger(__name__)

PAGE = "/admin/payments/receivers"


def place(region: Region, faction: Faction) -> str:
    return f"{region.value.upper()} {faction.value.capitalize()}"


async def show_one(db: AsyncSession, order: Order) -> None:
    """An order that has to be paid from now on: it got its first price, or an admin sent it back. The caller commits."""
    if order.status == OrderStatus.PENDING and order.total_gold > (order.gold_paid or 0) and not order.pay_to_character:
        row = (await db.execute(first_on(order.region, order.faction))).first()
        if row:
            order.pay_to_character, order.pay_to_realm = row


async def fill_waiting(db: AsyncSession) -> list[Order]:
    """Every order that has to be paid and could not say to whom gets the first one that there is now, with the whole time to
    pay. The caller commits, and then tells it (announce_filled)."""
    first = (
        select(GoldReceiver.region, GoldReceiver.faction, GoldReceiver.character_name, GoldReceiver.character_realm)
        .where(GoldReceiver.is_active.is_(True), OF_THE_PLATFORM)
        .distinct(GoldReceiver.region, GoldReceiver.faction)
        .order_by(GoldReceiver.region, GoldReceiver.faction, GoldReceiver.created_at, GoldReceiver.id)
        .subquery()
    )
    filled = list(await db.scalars(
        update(Order)
        .where(
            *waits_for_gold(), Order.pay_to_character.is_(None), Order.region == first.c.region, Order.faction == first.c.faction,
        )
        .values(pay_to_character=first.c.character_name, pay_to_realm=first.c.character_realm)
        .returning(Order)
        .execution_options(synchronize_session=False, populate_existing=True)
    ))
    for order in filled:
        if order.payment_due_at and not order.gold_paid:  # an order without a deadline does not get one now
            restart_period(order)
    return filled


async def announce_filled(orders: list[Order], tasks: BackgroundTasks) -> None:
    """After the commit: the ticket and the open page of each one said to wait for an admin."""
    for order in orders:
        if order.discord_channel_id:
            tasks.add_task(tell_bot, "payment-details", {"order_number": order.order_number}, again_after=TICKET_RETRIES)
        try:
            await manager.notify_order_update(
                {"order_id": str(order.id), "order_number": order.order_number}, str(order.customer_id),
            )
        except Exception:
            logger.warning("Could not refresh the pages of %s", order.order_number, exc_info=True)


async def tell_missed_hours(db: AsyncSession, tasks: BackgroundTasks) -> None:
    """One pass: the hour of a scheduled order came and nobody receives its gold, so its customer cannot pay it. The admins who can
    write a character hear it once for each hour, and the order goes on waiting."""
    missed = (  # waits_for_receiver, for a query
        *waits_for_gold(), Order.pay_to_character.is_(None), or_(Order.gold_paid.is_(None), Order.gold_paid == 0),
        Order.scheduled_for <= _utc_now_naive(), Order.missed_hour_told.is_distinct_from(Order.scheduled_for),
    )
    # Plain ids: a rollback expires every object of the session.
    for order_id in (await db.scalars(select(Order.id).where(*missed).order_by(Order.scheduled_for))).all():
        try:
            # If somebody else holds the row it is being told, or it is changing: the next pass looks again.
            order = await db.scalar(
                select(Order).where(Order.id == order_id, *missed).with_for_update(skip_locked=True).execution_options(populate_existing=True)
            )
            if order is None:
                await db.rollback()
                continue
            order.missed_hour_told = order.scheduled_for
            await db.commit()
            customer = await db.get(User, order.customer_id)
            await tell_admins(
                db, MANAGE_PAYMENTS, "No Gold Receiver for a Scheduled Order",
                f"Order {order.order_number} of {customer.discord_username} was for {time_mark(order.scheduled_for)}, and no "
                f"character receives the gold of {place(order.region, order.faction)}, so it cannot be paid. Write one in Gold Receivers: "
                "its time to pay starts then.",
                PAGE, order=order, tasks=tasks, discord=Discord.CHANNEL, call=True,
            )
        except Exception:
            await db.rollback()
            logger.error("Could not tell that nobody receives the gold of %s", order_id, exc_info=True)


async def missing(db: AsyncSession) -> list[dict]:
    """The regions and factions that have none on, and how many orders wait for one."""
    active = {tuple(row) for row in await db.execute(
        select(GoldReceiver.region, GoldReceiver.faction).where(GoldReceiver.is_active.is_(True), OF_THE_PLATFORM).distinct()
    )}
    waiting = {(region, faction): count for region, faction, count in await db.execute(
        select(Order.region, Order.faction, func.count(Order.id))
        .where(*waits_for_gold(), Order.pay_to_character.is_(None)).group_by(Order.region, Order.faction)
    )}
    return [
        {"region": region, "faction": faction, "waiting": waiting.get((region, faction), 0)}
        for region in Region for faction in Faction if (region, faction) not in active
    ]


async def announce_change(
    db: AsyncSession, receiver: GoldReceiver, change: str, tasks: BackgroundTasks, owner: User | None = None,
) -> None:
    """After the commit. Whoever changes the list sends the gold of every customer somewhere else: every admin who can do it
    hears of it, also the one who did it, in case it was not them. The audit log says who. `owner`: the advertiser who collects with
    it."""
    region, faction, name = receiver.region, receiver.faction, receiver.full_name
    where = f"the characters that receive the gold of {place(region, faction)}" + (f", as the one of {owner.discord_username}" if owner else "")
    what = {
        "added": f"added {name} to {where}", "removed": f"removed {name} from {where}",
    }.get(change) or f"{change} {name}, a character {f'of {owner.discord_username} ' if owner else ''}that receives the gold of {place(region, faction)}"
    row = (await db.execute(first_on(region, faction, owner.id if owner else None))).first()
    if owner:
        whose = owner.discord_username
        now = f"The customers of {whose} there can pay {row[0]}-{row[1]} now, and {whose} hands the gold over to an admin." if row else \
            f"{whose} cannot collect there now: an admin collects the orders that nobody has paid."
    else:
        now = f"New orders there are paid to {row[0]}-{row[1]} now." if row else \
            "There is none now: the customers of new orders wait for an admin in their ticket."
    await tell_admins(  # in private: it is about where the gold goes, and more people read the channel
        db, MANAGE_PAYMENTS, "Gold Receivers Changed", f"An admin {what}. {now}", PAGE, tasks=tasks, discord=Discord.PRIVATE,
        status="receivers_changed", push=False,
    )
