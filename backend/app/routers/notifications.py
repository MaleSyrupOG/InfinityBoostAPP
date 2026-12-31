"""Notification API endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict

from app.database import get_db
from app.models.notification import AdminNotice, Notification
from app.models.order import Order
from app.models.user import User
from app.routers.bot import verify_bot_key
from app.routers.orders._helpers import may_open
from app.services.admin_notices import in_their_channel
from app.services.auth import get_current_user
from app.services.notification_service import private_message


router = APIRouter(prefix="/notifications", tags=["Notifications"])
bot_router = APIRouter(prefix="/bot/notices", tags=["Bot Integration"], dependencies=[Depends(verify_bot_key)])


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: str
    title: str
    message: str
    is_read: bool
    order_number: str | None  # the order that they can open
    url: str | None  # the page that it is about, if it is another one
    created_at: datetime


class NotificationListResponse(BaseModel):
    notifications: list[NotificationResponse]
    total: int
    unread_count: int


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),  # the bell asks for all the ones that it shows at once, each time that one arrives
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's notifications."""
    query = select(Notification).where(Notification.user_id == user.id)

    if unread_only:
        query = query.where(Notification.is_read == False)

    # Count total
    count_result = await db.execute(
        select(func.count()).select_from(query.subquery())
    )
    total = count_result.scalar() or 0

    # Count unread
    unread_result = await db.execute(
        select(func.count()).select_from(
            select(Notification)
            .where(Notification.user_id == user.id)
            .where(Notification.is_read == False)
            .subquery()
        )
    )
    unread_count = unread_result.scalar() or 0

    # Paginate
    query = query.order_by(Notification.created_at.desc(), Notification.id)
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    notifications = result.scalars().all()

    # The bell links to the order. Whoever lost it, or left its team, reads its number in the text and cannot open it.
    orders = await db.scalars(
        select(Order).options(selectinload(Order.order_boosters))
        .where(Order.id.in_({notif.order_id for notif in notifications if notif.order_id}))
    )
    numbers = {order.id: order.order_number for order in orders if may_open(order, user)}

    response_notifications = []
    for notif in notifications:
        response_notifications.append(NotificationResponse(
            id=str(notif.id),
            type=notif.type.value,
            title=notif.title,
            message=notif.message,
            is_read=notif.is_read,
            order_number=numbers.get(notif.order_id),
            url=notif.url,
            created_at=notif.created_at
        ))

    return NotificationListResponse(
        notifications=response_notifications,
        total=total,
        unread_count=unread_count
    )


@router.get("/unread-count")
async def get_unread_count(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get count of unread notifications."""
    result = await db.execute(
        select(func.count()).select_from(
            select(Notification)
            .where(Notification.user_id == user.id)
            .where(Notification.is_read == False)
            .subquery()
        )
    )
    count = result.scalar() or 0
    return {"unread_count": count}


@router.post("/{notification_id}/read")
async def mark_notification_read(
    notification_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Mark a notification as read."""
    result = await db.execute(
        select(Notification)
        .where(Notification.id == notification_id)
        .where(Notification.user_id == user.id)
    )
    notification = result.scalar_one_or_none()

    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")

    notification.is_read = True
    notification.read_at = datetime.now(timezone.utc).replace(tzinfo=None)

    await db.commit()

    return {"success": True}


@router.post("/read-all")
async def mark_all_notifications_read(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Mark all notifications as read."""
    await db.execute(
        update(Notification)
        .where(Notification.user_id == user.id)
        .where(Notification.is_read == False)
        .values(is_read=True, read_at=datetime.now(timezone.utc).replace(tzinfo=None))
    )

    await db.commit()

    return {"success": True}


@router.delete("/{notification_id}")
async def delete_notification(
    notification_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a notification."""
    result = await db.execute(
        select(Notification)
        .where(Notification.id == notification_id)
        .where(Notification.user_id == user.id)
    )
    notification = result.scalar_one_or_none()

    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")

    await db.delete(notification)
    await db.commit()

    return {"success": True}


# ------------------------------------------------------------------------------------------- Discord

AT_ONCE = 100  # what is left is for the next time that the bot asks


@bot_router.get("")
async def list_unsaid_notices(db: AsyncSession = Depends(get_db)):
    """What Discord has not said yet and is still of some use, the oldest first: the bot was off, or it could not send it. The private
    messages, and after them what the channel of the admins has to say. Each one is as the bot gets it when it is told."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows = await db.execute(
        select(Notification, User.discord_id, Order.order_number).join(User, User.id == Notification.user_id)
        .outerjoin(Order, Order.id == Notification.order_id)
        .where(Notification.discord_until > now).order_by(Notification.created_at).limit(AT_ONCE)
    )
    for_admins = await db.scalars(
        select(AdminNotice).where(AdminNotice.discord_until > now).order_by(AdminNotice.created_at).limit(AT_ONCE)
    )
    return [
        private_message(
            discord_id=discord_id, title=notice.title, message=notice.message, order_number=number, status=notice.look, service_name=None,
            url=notice.url, notice_id=str(notice.id),
        ) for notice, discord_id, number in rows
    ] + [in_their_channel(one.title, one.message, one.url, one.call_admins, notice_id=str(one.id)) for one in for_admins]


@bot_router.post("/{notification_id}/said")
async def notice_was_said(notification_id: UUID, db: AsyncSession = Depends(get_db)):
    """Discord has said it, or whoever it is for takes no private messages: it is not kept any more."""
    notice = await db.get(Notification, notification_id) or await db.get(AdminNotice, notification_id)
    if not notice:
        raise HTTPException(status_code=404, detail="Notification not found")
    notice.discord_until = None
    await db.commit()
    return {"success": True}
