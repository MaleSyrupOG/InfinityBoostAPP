"""Notification service for creating and sending notifications."""
import logging

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
from datetime import datetime
import httpx

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.models.notification import Notification, NotificationType
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.websocket import manager

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url
FRONTEND_URL = _settings.frontend_url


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


async def notify_person(
    db: AsyncSession, user: User, notification_type: NotificationType, title: str, message: str, tasks: BackgroundTasks, *,
    order: Order | None = None,
) -> None:
    """Tell one person something that is not a change of their order: in the bell, in their open pages and in Discord.

    Call it after the commit of what it tells: a notice that fails is only logged. Discord hears it after the answer, which
    does not wait for it.
    """
    number, order_id = (order.order_number, order.id) if order else (None, None)
    user_id, discord_id = str(user.id), user.discord_id
    try:
        async with db.begin_nested():
            notification = await create_notification(db, user.id, notification_type, title, message, order_id)
        await db.commit()
        await manager.send_personal({"type": "notification", "data": {
            "id": str(notification.id), "notification_type": notification_type.value, "title": title, "message": message,
            "order_number": number, "order_id": str(order_id) if order_id else None,
            "created_at": notification.created_at.isoformat(),
        }}, user_id)
    except Exception:
        logger.warning("Could not tell somebody on the web: %s", title, exc_info=True)
    tasks.add_task(send_discord_notification, discord_id, title, message, number, notification_type.value)


async def notify_order_status_change(
    db: AsyncSession,
    order: Order,
    old_status: OrderStatus,
    new_status: OrderStatus,
    service_name: str = None,
    discord_dm: bool = True,
):
    """Create notification and send via WebSocket/Discord when order status changes.

    `discord_dm=False` when the bot already tells this change to the customer by itself.
    """
    if old_status == new_status:
        return

    # Get customer info
    customer_result = await db.execute(select(User).where(User.id == order.customer_id))
    customer = customer_result.scalar_one_or_none()
    if not customer:
        return

    # Get status message config
    status_config = STATUS_MESSAGES.get(new_status)
    if not status_config:
        return

    # Format message
    title = status_config["title"]
    message = status_config["message"].format(order_number=order.order_number)
    if new_status == OrderStatus.IN_PROGRESS and order.required_boosters > 1:
        message = f"Your order {order.order_number} is now being worked on by your team!"

    # Create notification in database
    notification = await create_notification(
        db=db,
        user_id=customer.id,
        notification_type=status_config["type"],
        title=title,
        message=message,
        order_id=order.id
    )

    # Send via WebSocket to connected clients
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
        str(customer.id)
    )

    # Send push notification
    try:
        from app.services.push_service import send_push_notification
        await send_push_notification(
            db=db,
            user_id=customer.id,
            title=title,
            body=message,
            url=f"/orders",
            tag=f"order-{order.order_number}",
            data={"type": "order_update", "order_number": order.order_number, "status": new_status.value}
        )
    except Exception as e:  # Intentionally broad: dynamic import + push API errors must not crash primary operation
        logger.warning("Failed to send push notification: %s", e)

    # Send email notification
    if customer.email and customer.email_order_updates:
        try:
            from app.services.email_service import send_order_status_update
            send_order_status_update(
                to_email=customer.email,
                customer_name=customer.discord_username,
                order_number=order.order_number,
                service_name=service_name or "Boost Service",
                new_status=new_status.value
            )
        except Exception as e:  # Intentionally broad: dynamic import + SMTP errors must not crash primary operation
            logger.warning("Failed to send email notification: %s", e)

    # Send Discord DM via bot webhook
    if customer.discord_id and discord_dm:
        # For completed orders, use the order-complete webhook with feedback button
        if new_status == OrderStatus.COMPLETED:
            await send_order_complete_notification(
                discord_id=customer.discord_id,
                order_number=order.order_number,
                service_name=service_name,
                discord_channel_id=order.discord_channel_id,
                team=order.required_boosters > 1,
            )
        else:
            await send_discord_notification(
                discord_id=customer.discord_id,
                title=title,
                message=message,
                order_number=order.order_number,
                status=new_status.value,
                service_name=service_name
            )


async def notify_price_set(
    db: AsyncSession,
    order: Order,
    new_price: int
):
    """Notify customer when price is set for custom order."""
    customer_result = await db.execute(select(User).where(User.id == order.customer_id))
    customer = customer_result.scalar_one_or_none()
    if not customer:
        return

    title = "Price Set for Your Order"
    message = f"The price for your custom order {order.order_number} has been set to {new_price:,}g. Please proceed with payment."

    notification = await create_notification(
        db=db,
        user_id=customer.id,
        notification_type=NotificationType.PRICE_SET,
        title=title,
        message=message,
        order_id=order.id
    )

    # Send via WebSocket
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
        str(customer.id)
    )

    # Send push notification
    try:
        from app.services.push_service import send_push_notification
        await send_push_notification(
            db=db,
            user_id=customer.id,
            title=title,
            body=message,
            url=f"/orders",
            tag=f"price-set-{order.order_number}",
            data={"type": "price_set", "order_number": order.order_number}
        )
    except Exception as e:  # Intentionally broad: dynamic import + push API errors must not crash primary operation
        logger.warning("Failed to send push notification: %s", e)

    # Send email notification
    if customer.email and customer.email_order_updates:
        try:
            from app.services.email_service import send_price_set_notification
            send_price_set_notification(
                to_email=customer.email,
                customer_name=customer.discord_username,
                order_number=order.order_number,
                service_name="Boost Service",
                total_gold=new_price
            )
        except Exception as e:  # Intentionally broad: dynamic import + SMTP errors must not crash primary operation
            logger.warning("Failed to send email notification: %s", e)

    # Send Discord DM
    if customer.discord_id:
        await send_discord_notification(
            discord_id=customer.discord_id,
            title=title,
            message=message,
            order_number=order.order_number,
            status="price_set"
        )


async def notify_booster_assigned(
    db: AsyncSession,
    order: Order,
    booster_name: str
):
    """Notify customer when booster is assigned."""
    customer_result = await db.execute(select(User).where(User.id == order.customer_id))
    customer = customer_result.scalar_one_or_none()
    if not customer:
        return

    title = "Booster Assigned"
    message = f"A booster ({booster_name}) has been assigned to your order {order.order_number}!"

    notification = await create_notification(
        db=db,
        user_id=customer.id,
        notification_type=NotificationType.BOOSTER_ASSIGNED,
        title=title,
        message=message,
        order_id=order.id
    )

    # Send via WebSocket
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
        str(customer.id)
    )

    # Send push notification
    try:
        from app.services.push_service import send_push_notification
        await send_push_notification(
            db=db,
            user_id=customer.id,
            title=title,
            body=message,
            url=f"/orders",
            tag=f"booster-assigned-{order.order_number}",
            data={"type": "booster_assigned", "order_number": order.order_number}
        )
    except Exception as e:  # Intentionally broad: dynamic import + push API errors must not crash primary operation
        logger.warning("Failed to send push notification: %s", e)

    # Send email notification
    if customer.email and customer.email_order_updates:
        try:
            from app.services.email_service import send_booster_assigned
            send_booster_assigned(
                to_email=customer.email,
                customer_name=customer.discord_username,
                order_number=order.order_number,
                service_name="Boost Service",
                booster_name=booster_name
            )
        except Exception as e:  # Intentionally broad: dynamic import + SMTP errors must not crash primary operation
            logger.warning("Failed to send email notification: %s", e)

    # Send Discord DM
    if customer.discord_id:
        await send_discord_notification(
            discord_id=customer.discord_id,
            title=title,
            message=message,
            order_number=order.order_number,
            status="booster_assigned"
        )


async def send_discord_notification(
    discord_id: str,
    title: str,
    message: str,
    order_number: str | None,
    status: str,
    service_name: str = None
):
    """Send notification via Discord DM through bot webhook."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/notification",
                json={
                    "discord_id": discord_id,
                    "title": title,
                    "message": message,
                    "order_number": order_number,
                    "status": status,
                    "service_name": service_name
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to send Discord notification: %s", e)


async def send_order_complete_notification(
    discord_id: str,
    order_number: str,
    service_name: str = None,
    discord_channel_id: str = None,
    team: bool = False,
):
    """Send order completion notification with feedback button. `team`: it asks about all of them."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-complete",
                json={
                    "customer_discord_id": discord_id,
                    "order_number": order_number,
                    "service_name": service_name,
                    "discord_channel_id": discord_channel_id,
                    "team": team,
                    "frontend_url": FRONTEND_URL
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to send order complete notification: %s", e)


async def send_review_reminder(
    discord_id: str,
    order_number: str,
    service_name: str = None,
):
    """Send review reminder DM via bot webhook."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/review-reminder",
                json={
                    "customer_discord_id": discord_id,
                    "order_number": order_number,
                    "service_name": service_name,
                    "frontend_url": FRONTEND_URL,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to send review reminder: %s", e)


async def notify_gift_card_delivered(
    db: AsyncSession,
    user_id: UUID,
    gift_card_code: str,
    gift_card_value: int,
    order_id: UUID | None = None,
    recipient_name: str = None
):
    """Notify customer when their gift card is ready."""
    customer_result = await db.execute(select(User).where(User.id == user_id))
    customer = customer_result.scalar_one_or_none()
    if not customer:
        return

    title = "Your Gift Card is Ready! 🎁"
    message = f"Your gift card has been created!\n\n**Code:** `{gift_card_code}`\n**Value:** {gift_card_value:,} Gold\n\nYou can redeem this code on the Gift Cards page or share it with someone special."

    if recipient_name:
        message = f"Gift card for {recipient_name} has been created!\n\n**Code:** `{gift_card_code}`\n**Value:** {gift_card_value:,} Gold\n\nShare this code with {recipient_name} - they can redeem it on the Gift Cards page!"

    notification = await create_notification(
        db=db,
        user_id=user_id,
        notification_type=NotificationType.GIFT_CARD_DELIVERED,
        title=title,
        message=message,
        order_id=order_id
    )

    # Send via WebSocket
    await manager.send_personal(
        {
            "type": "notification",
            "data": {
                "id": str(notification.id),
                "notification_type": notification.type.value,
                "title": title,
                "message": message,
                "gift_card_code": gift_card_code,
                "gift_card_value": gift_card_value,
                "order_id": str(order_id) if order_id else None,
                "created_at": notification.created_at.isoformat()
            }
        },
        str(customer.id)
    )

    # Send Discord DM
    if customer.discord_id:
        await send_discord_gift_card_notification(
            discord_id=customer.discord_id,
            gift_card_code=gift_card_code,
            gift_card_value=gift_card_value,
            recipient_name=recipient_name
        )


async def send_discord_gift_card_notification(
    discord_id: str,
    gift_card_code: str,
    gift_card_value: int,
    recipient_name: str = None
):
    """Send gift card code via Discord DM through bot webhook."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/gift-card",
                json={
                    "discord_id": discord_id,
                    "gift_card_code": gift_card_code,
                    "gift_card_value": gift_card_value,
                    "recipient_name": recipient_name,
                    "frontend_url": f"{FRONTEND_URL}/gift-cards"
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to send gift card Discord notification: %s", e)


async def notify_admins_order_ready_for_completion(
    db: AsyncSession,
    order: Order,
    booster_name: str,
    service_name: str = None
):
    """Notify all admins when a booster marks an order as ready for completion."""
    # Get all admin users
    result = await db.execute(select(User).where(User.role == UserRole.ADMIN))
    admins = result.scalars().all()

    if not admins:
        logger.warning("No admins found to notify of order ready for completion")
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

        # Send push notification
        try:
            from app.services.push_service import send_push_notification
            await send_push_notification(
                db=db,
                user_id=admin.id,
                title=title,
                body=message,
                url=f"/admin",
                tag=f"order-ready-{order.order_number}",
                data={"type": "order_ready_for_completion", "order_number": order.order_number}
            )
        except Exception as e:  # Intentionally broad: dynamic import + push API errors must not crash primary operation
            logger.warning("Failed to send push notification to admin: %s", e)
