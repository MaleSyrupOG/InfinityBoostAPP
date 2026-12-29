"""Notification service for creating and sending notifications."""
import logging
from typing import Awaitable, Callable

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.models.notification import Notification, NotificationType
from app.models.order import Order, OrderStatus
from app.models.service import Service
from app.models.user import User
from app.permissions import MANAGE_ORDERS
from app.services import email_service, push_service
from app.services.bot_webhook import tell_bot
from app.services.payment_deadline import waits_for_receiver
from app.websocket import manager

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
    order_id: UUID | None = None
) -> Notification:
    """Create a notification in the database."""
    notification = Notification(
        user_id=user_id,
        order_id=order_id,
        type=notification_type,
        title=title,
        message=message
    )
    db.add(notification)
    await db.flush()
    return notification


def order_page(order_number: str) -> str:
    """Where the customer sees their order."""
    return f"/lookup?order={order_number}"


async def notify_person(
    db: AsyncSession, user: User, notification_type: NotificationType, title: str, message: str, tasks: BackgroundTasks, *,
    order: Order | None = None, live: dict | None = None, status: str | None = None, url: str | None = None,
) -> None:
    """Tell one person something: in the bell, in their open pages and in Discord.

    Call it after the commit of what it tells: a notice that fails is only logged. Discord hears it after the answer, which
    does not wait for it. `live` is the message of a pop-up of its own, and `status` the look of the message of Discord.
    """
    number, order_id = (order.order_number, order.id) if order else (None, None)
    user_id, discord_id = str(user.id), user.discord_id
    try:
        async with db.begin_nested():
            notification = await create_notification(db, user.id, notification_type, title, message, order_id)
        await db.commit()
        await manager.send_personal(live or {"type": "notification", "data": {
            "id": str(notification.id), "notification_type": notification_type.value, "title": title, "message": message,
            "order_number": number, "order_id": str(order_id) if order_id else None,
            "created_at": notification.created_at.isoformat(),
        }}, user_id)
    except Exception:
        logger.warning("Could not tell somebody on the web: %s", title, exc_info=True)
    tasks.add_task(
        send_discord_notification, discord_id=discord_id, title=title, message=message, order_number=number,
        status=status or notification_type.value, url=url,
    )


async def _tell_customer(
    db: AsyncSession, order: Order, notification_type: NotificationType, title: str, message: str, *,
    tag: str, data: dict, send_mail: Callable[..., bool], service_name: str | None = None, **mail,
) -> tuple[User | None, str | None]:
    """The customer hears of their order in the bell, in their open pages, on their phone and by email.

    Returns who they are and what they bought, for the message of Discord.
    """
    customer = await db.scalar(select(User).where(User.id == order.customer_id))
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
            service_name=service_name or "Boost Service", **mail,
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
):
    """Tell the customer that their order changed.

    `discord_dm=False` when the bot tells this change to the customer by itself.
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

    customer, service_name = await _tell_customer(
        db, order, status_config["type"], title, message, tag="order", data={"type": "order_update", "status": new_status.value},
        send_mail=email_service.send_order_status_update, service_name=service_name, new_status=new_status.value,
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
        todo = f"{left:,}g is left to pay before {due:%d %b %Y, %H:%M} UTC. If it does not arrive by then, the order is cancelled."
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
):
    """A private message of Discord. `status` is its colour and its icon, and `url` the page of the web that it opens."""
    await tell_bot("notification", {
        "discord_id": discord_id, "title": title, "message": message, "order_number": order_number, "status": status,
        "service_name": service_name, "url": url,
    })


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


async def notify_admins_order_ready_for_completion(
    db: AsyncSession,
    order: Order,
    booster_name: str,
    service_name: str = None
):
    """Tell the admins who can complete it that an order is at its last stage."""
    from app.services.team_sync import admins_who_can  # it imports this module

    admins = await admins_who_can(db, MANAGE_ORDERS)
    if not admins:
        logger.warning("Nobody can complete the orders that are ready")
        return

    title = "Order Ready for Completion"
    message = f"Order {order.order_number} ({service_name or 'Boost'}) is ready to be marked complete. Booster: {booster_name}"

    for admin in admins:
        # Create notification in database
        notification = await create_notification(
            db=db,
            user_id=admin.id,
            notification_type=NotificationType.ORDER_READY_FOR_COMPLETION,
            title=title,
            message=message,
            order_id=order.id
        )

        # Send via WebSocket to connected admin clients
        await manager.send_personal(
            {
                "type": "notification",
                "data": {
                    "id": str(notification.id),
                    "notification_type": notification.type.value,
                    "title": title,
                    "message": message,
                    "order_number": order.order_number,
                    "order_id": str(order.id),
                    "created_at": notification.created_at.isoformat()
                }
            },
            str(admin.id)
        )

        push_service.push_soon(
            user_id=admin.id, title=title, body=message, url="/admin", tag=f"order-ready-{order.order_number}",
            data={"type": "order_ready_for_completion", "order_number": order.order_number},
        )
