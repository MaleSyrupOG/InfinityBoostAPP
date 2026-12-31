"""Notification service for creating and sending notifications."""
import logging
from typing import Awaitable, Callable

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
from datetime import datetime

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.models.notification import Notification, NotificationType
from app.models.order import Order, OrderStatus
from app.models.service import Service
from app.models.user import User
from app.services import email_service, push_service
from app.services.bot_webhook import tell_bot
from app.services.payment_deadline import waits_for_receiver
from app.websocket import manager
from app.wording import time_mark

FRONTEND_URL = get_settings().frontend_url


# Status change titles and messages
STATUS_MESSAGES = {
    OrderStatus.PENDING: {
        "type": NotificationType.ORDER_CREATED,
        "title": "Order Created",
        "message": "Your order {order_number} has been created and is awaiting payment."
    },
    OrderStatus.CONFIRMED: {
        "type": NotificationType.ORDER_CONFIRMED,
        "title": "Payment Confirmed",
        "message": "Payment for order {order_number} has been confirmed! A booster will be assigned soon."
    },
    OrderStatus.IN_PROGRESS: {
        "type": NotificationType.ORDER_IN_PROGRESS,
        "title": "Order In Progress",
        "message": "Your order {order_number} is now being worked on by a booster!"
    },
    OrderStatus.COMPLETED: {
        "type": NotificationType.ORDER_COMPLETED,
        "title": "Order Completed",
        "message": "Your order {order_number} has been completed! Thank you for choosing us."
    },
    OrderStatus.CANCELLED: {
        "type": NotificationType.ORDER_CANCELLED,
        "title": "Order Cancelled",
        "message": "Your order {order_number} has been cancelled."
    }
}


async def create_notification(
    db: AsyncSession,
    user_id: UUID,
    notification_type: NotificationType,
    title: str,
    message: str,
    order_id: UUID | None = None,
    url: str | None = None,
    discord_until: datetime | None = None,
    look: str | None = None,
) -> Notification:
    """Create a notification in the database. `url`: the page that it opens, if it is not the one of its order. `discord_until` and
    `look`: Discord has to say it too, also later (notify_person)."""
    notification = Notification(
        user_id=user_id,
        order_id=order_id,
        type=notification_type,
        title=title,
        message=message,
        url=url,
        discord_until=discord_until,
        look=look,
    )
    db.add(notification)
    await db.flush()
    return notification


def order_page(order_number: str) -> str:
    """Where the customer sees their order."""
    return f"/lookup?order={order_number}"


async def in_the_bell(
    db: AsyncSession, user: User, notification_type: NotificationType, title: str, message: str, *,
    order: Order | None = None, live: dict | None = None, url: str | None = None, first: dict | None = None, short: str | None = None,
    discord_until: datetime | None = None, look: str | None = None,
) -> Notification | None:
    """Tell one person something on the web: in the bell and in their open pages. After the commit of what it tells: a notice that
    fails is only logged. Returns the one of the bell.

    `live` is the message of a pop-up of its own, in place of the one of the bell, and `first` one that goes before it. `short` is
    what the pop-up says of a message that is too long for one.
    """
    number, order_id = (order.order_number, order.id) if order else (None, None)
    user_id, notification = str(user.id), None
    try:
        if first:
            await manager.send_personal(first, user_id)
        async with db.begin_nested():
            notification = await create_notification(db, user.id, notification_type, title, message, order_id, url, discord_until, look)
        await db.commit()
        await manager.send_personal(live or {"type": "notification", "data": {
            "id": str(notification.id), "notification_type": notification_type.value, "title": title, "message": short or message,
            "order_number": number, "order_id": str(order_id) if order_id else None,
            "created_at": notification.created_at.isoformat(),
        }}, user_id)
    except Exception:
        logger.warning("Could not tell somebody on the web: %s", notification_type.value, exc_info=True)
    return notification


async def notify_person(
    db: AsyncSession, user: User, notification_type: NotificationType, title: str, message: str, tasks: BackgroundTasks, *,
    order: Order | None = None, live: dict | None = None, status: str | None = None, url: str | None = None,
    until: datetime | None = None, bell_opens_url: bool = False,
) -> None:
    """Tell one person something: in the bell, in their open pages and in Discord.

    `url` is the page that Discord opens. The bell opens the one of its order, or with `bell_opens_url` the same.

    Call it after the commit of what it tells. Discord hears it after the answer, which does not wait for it. `live` is the message
    of a pop-up of its own, and `status` the look of the message of Discord.

    With `until`, Discord says it once also if the bot was off: it is kept until then, the bot asks for what it did not hear, and marks
    what it has said (routers/notifications.py).
    """
    number, discord_id, look = order.order_number if order else None, user.discord_id, status or notification_type.value
    kept = await in_the_bell(
        db, user, notification_type, title, message, order=order, live=live,
        **({"url": url, "discord_until": until, "look": look} if until else {"url": url} if bell_opens_url else {}),
    )
    tasks.add_task(
        send_discord_notification, discord_id=discord_id, title=title, message=message, order_number=number,
        status=look, url=url, notice_id=str(kept.id) if until and kept else None,
    )


async def _tell_customer(
    db: AsyncSession, order: Order, notification_type: NotificationType, title: str, message: str, *,
    tag: str, data: dict, send_mail: Callable[..., bool], service_name: str | None = None, **mail,
) -> tuple[User | None, str | None]:
    """The customer hears of their order in the bell, in their open pages, on their phone and by email.

    Returns who they are and what they bought, for the message of Discord.
    """
    customer = await db.scalar(select(User).where(User.id == order.customer_id))
    if order.raid_run_id:
        from app.services.raid_notices import run_of_order  # it imports this module

        service_name = await run_of_order(db, order)
    service_name = service_name or order.sold_as(await db.get(Service, order.service_id) if order.service_id else None)
    if not customer:
        return None, service_name
    notification = await create_notification(
        db=db, user_id=customer.id, notification_type=notification_type, title=title, message=message, order_id=order.id,
    )
    await manager.send_personal({"type": "notification", "data": {
        "id": str(notification.id), "notification_type": notification.type.value, "title": title, "message": message,
        "order_number": order.order_number, "order_id": str(order.id), "created_at": notification.created_at.isoformat(),
    }}, str(customer.id))

    push_service.push_soon(
        user_id=customer.id, title=title, body=message, url=order_page(order.order_number),
        tag=f"{tag}-{order.order_number}", data={**data, "order_number": order.order_number},
    )

    if customer.email and customer.email_order_updates:
        email_service.mail_soon(
            send_mail, to_email=customer.email, customer_name=customer.discord_username, order_number=order.order_number,
            service_name=service_name, **mail,
        )
    return customer, service_name


async def _in_discord(tasks: BackgroundTasks | None, send: Callable[..., Awaitable], **message) -> None:
    """A message of Discord can take ten seconds: with `tasks`, the answer does not wait for it."""
    if tasks is None:
        await send(**message)
    else:
        tasks.add_task(send, **message)


async def notify_order_status_change(
    db: AsyncSession,
    order: Order,
    old_status: OrderStatus,
    new_status: OrderStatus,
    service_name: str = None,
    discord_dm: bool = True,
    tasks: BackgroundTasks | None = None,
    note: str | None = None,
):
    """Tell the customer that their order changed.

    `discord_dm=False` when the bot tells this change to the customer by itself. `note`: what else they have to know of it.
    """
    status_config = STATUS_MESSAGES.get(new_status)
    if old_status == new_status or not status_config:
        return

    number, team = order.order_number, order.required_boosters > 1
    title = status_config["title"]
    message = status_config["message"].format(order_number=number)
    if new_status == OrderStatus.IN_PROGRESS and team:
        message = f"Your order {number} is now being worked on by your team!"
    elif new_status == OrderStatus.CONFIRMED and order.booster_id:
        message = f"Payment for order {number} has been confirmed! Your {'team' if team else 'booster'} will start soon."
    if note:
        message = f"{message} {note}"

    customer, service_name = await _tell_customer(
        db, order, status_config["type"], title, message, tag="order", data={"type": "order_update", "status": new_status.value},
        send_mail=email_service.send_order_status_update, service_name=service_name, new_status=new_status.value,
        **({"note": note} if note else {}),
    )
    if not customer or not customer.discord_id or not discord_dm:
        return
    if new_status == OrderStatus.COMPLETED:
        # With the button to leave a review. It closes the ticket for the customer too.
        await _in_discord(
            tasks, send_order_complete_notification, discord_id=customer.discord_id, order_number=number,
            service_name=service_name, discord_channel_id=order.discord_channel_id, team=team,
        )
    else:
        await _in_discord(
            tasks, send_discord_notification, discord_id=customer.discord_id, title=title, message=message, order_number=number,
            status=new_status.value, service_name=service_name, url=order_page(number),
        )


async def notify_price_set(db: AsyncSession, order: Order, new_price: int, tasks: BackgroundTasks | None = None):
    """Tell the customer that an admin set the price of their order, or changed it."""
    paid = order.gold_paid or 0
    left = new_price - paid
    if left <= 0:
        todo = "It is paid in full."
    elif paid:
        todo = f"You have paid {paid:,}g, and {left:,}g is left to pay."
        if order.was_collected and order.pay_to_character:  # what is left goes to the platform, and not to whom they paid before
            advertiser = await db.get(User, order.advertiser_id)
            todo = (
                f"You have paid {paid:,}g. Pay the other {left:,}g to {order.pay_to_character}-{order.pay_to_realm}, and not to "
                f"{advertiser.discord_username}."
            )
    elif waits_for_receiver(order):
        todo = "An admin will tell you which character receives the gold, and your time to pay starts then."
    else:
        todo = "Please proceed with payment."
    title = "Price Set for Your Order"
    team = f" It pays the whole team of {order.required_boosters} boosters." if order.required_boosters > 1 else ""
    message = f"The price for your order {order.order_number} has been set to {new_price:,}g.{team} {todo}"
    customer, service_name = await _tell_customer(
        db, order, NotificationType.PRICE_SET, title, message, tag="price-set", data={"type": "price_set"},
        send_mail=email_service.send_price_set_notification, total_gold=new_price, todo=todo,
    )
    if customer and customer.discord_id:
        await _in_discord(
            tasks, send_discord_notification, discord_id=customer.discord_id, title=title, message=message,
            order_number=order.order_number, status="price_set", service_name=service_name, url=order_page(order.order_number),
        )


async def notify_payment_again(db: AsyncSession, order: Order, tasks: BackgroundTasks | None = None):
    """Tell the customer that an admin sent their order back to wait for its payment, and until when they have."""
    left, due = order.total_gold - (order.gold_paid or 0), order.pay_before
    if left <= 0:
        todo = "An admin is looking at its payment."
    elif due:
        todo = f"{left:,}g is left to pay before {time_mark(due)}. If it does not arrive by then, the order is cancelled."
    else:
        todo = f"{left:,}g is left to pay."
        if waits_for_receiver(order):
            todo += " An admin will tell you which character receives it, and your time to pay starts then."
    title, message = "Payment Needed Again", f"Order {order.order_number} waits for its payment again. {todo}"
    customer, service_name = await _tell_customer(
        db, order, NotificationType.PROGRESS_UPDATE, title, message, tag="payment", data={"type": "order_update", "status": "pending"},
        send_mail=email_service.send_payment_again, todo=todo,
    )
    if customer and customer.discord_id:
        await _in_discord(
            tasks, send_discord_notification, discord_id=customer.discord_id, title=title, message=message,
            order_number=order.order_number, status=OrderStatus.PENDING.value, service_name=service_name,
            url=order_page(order.order_number),
        )


async def notify_booster_assigned(
    db: AsyncSession, order: Order, booster_name: str, tasks: BackgroundTasks | None = None,
):
    """Tell the customer who their booster is, or who leads their team."""
    title = "Booster Assigned"
    message = f"A booster ({booster_name}) has been assigned to your order {order.order_number}!"
    customer, service_name = await _tell_customer(
        db, order, NotificationType.BOOSTER_ASSIGNED, title, message, tag="booster-assigned", data={"type": "booster_assigned"},
        send_mail=email_service.send_booster_assigned, booster_name=booster_name,
    )
    if customer and customer.discord_id:
        await _in_discord(
            tasks, send_discord_notification, discord_id=customer.discord_id, title=title, message=message,
            order_number=order.order_number, status="booster_assigned", service_name=service_name,
            url=order_page(order.order_number),
        )


async def send_discord_notification(
    discord_id: str,
    title: str,
    message: str,
    order_number: str | None,
    status: str,
    service_name: str = None,
    url: str | None = None,
    notice_id: str | None = None,
):
    """A private message of Discord. `status` is its colour and its icon, and `url` the page of the web that it opens. `notice_id`: it
    is kept until the bot says that it has said it."""
    await tell_bot("notification", private_message(
        discord_id=discord_id, title=title, message=message, order_number=order_number, status=status, service_name=service_name, url=url,
        notice_id=notice_id,
    ))


def private_message(*, notice_id: str | None = None, **said) -> dict:
    """What the bot gets of a notice for one person, whether it is told or asks for it."""
    return {**said, **({"notice_id": notice_id} if notice_id else {})}


async def send_order_complete_notification(
    discord_id: str,
    order_number: str,
    service_name: str = None,
    discord_channel_id: str = None,
    team: bool = False,
):
    """Send order completion notification with feedback button. `team`: it asks about all of them."""
    await tell_bot("order-complete", {
        "customer_discord_id": discord_id, "order_number": order_number, "service_name": service_name,
        "discord_channel_id": discord_channel_id, "team": team, "frontend_url": FRONTEND_URL,
    })


async def send_review_reminder(
    discord_id: str,
    order_number: str,
    service_name: str = None,
):
    """Send review reminder DM via bot webhook."""
    await tell_bot("review-reminder", {
        "customer_discord_id": discord_id, "order_number": order_number, "service_name": service_name,
        "frontend_url": FRONTEND_URL,
    })
