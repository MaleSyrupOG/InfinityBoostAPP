"""Which character receives the gold of an order, and who hears that the list changed.

An order keeps the first one that its customer was shown (Order.pay_to): a change in the list is for the next orders, or
somebody would pay the old one without knowing. A new order gets it when it is saved (models/gold_receiver.py). If its
region and faction have none, its customer waits for an admin in the ticket, and it gets the first one that there is.
"""
import logging

from fastapi import BackgroundTasks
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.gold_receiver import GoldReceiver, first_on, waits_for_gold
from app.models.notification import NotificationType
from app.models.order import Faction, Order, OrderStatus, Region
from app.permissions import MANAGE_PAYMENTS
from app.services.bot_webhook import TICKET_RETRIES, tell_bot
from app.services.notification_service import notify_person
from app.services.payment_deadline import restart_period
from app.services.team_sync import admins_who_can
from app.websocket import manager

logger = logging.getLogger(__name__)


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
        .where(GoldReceiver.is_active.is_(True))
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


async def missing(db: AsyncSession) -> list[dict]:
    """The regions and factions that have none on, and how many orders wait for one."""
    active = {tuple(row) for row in await db.execute(
        select(GoldReceiver.region, GoldReceiver.faction).where(GoldReceiver.is_active.is_(True)).distinct()
    )}
    waiting = {(region, faction): count for region, faction, count in await db.execute(
        select(Order.region, Order.faction, func.count(Order.id))
        .where(*waits_for_gold(), Order.pay_to_character.is_(None)).group_by(Order.region, Order.faction)
    )}
    return [
        {"region": region, "faction": faction, "waiting": waiting.get((region, faction), 0)}
        for region in Region for faction in Faction if (region, faction) not in active
    ]


async def announce_change(db: AsyncSession, receiver: GoldReceiver, change: str, tasks: BackgroundTasks) -> None:
    """After the commit. Whoever changes the list sends the gold of every customer somewhere else: every admin who can do it
    hears of it, also the one who did it, in case it was not them. The audit log says who."""
    region, faction, name = receiver.region, receiver.faction, receiver.full_name
    where = f"the characters that receive the gold of {place(region, faction)}"
    what = {
        "added": f"added {name} to {where}", "removed": f"removed {name} from {where}",
    }.get(change) or f"{change} {name}, a character that receives the gold of {place(region, faction)}"
    row = (await db.execute(first_on(region, faction))).first()
    now = f"New orders there are paid to {row[0]}-{row[1]} now." if row else \
        "There is none now: the customers of new orders wait for an admin in their ticket."
    for admin in await admins_who_can(db, MANAGE_PAYMENTS):
        await notify_person(
            db, admin, NotificationType.PROGRESS_UPDATE, "Gold Receivers Changed", f"An admin {what}. {now}", tasks,
            status="receivers_changed", url="/admin/payments/receivers",
        )
    await db.commit()
