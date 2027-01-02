"""The pictures of the progress of an order: one set of rules for the web and for Discord.

The web lists them, and the bot sends each one once to the ticket of the order, or to the customer. The notice to the
bot only says that there is something new: what it has to show or delete is read from here, also after it was off.
"""
import logging
import uuid
from datetime import timedelta

import aiofiles
from fastapi import BackgroundTasks, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.customer_experience import OrderScreenshot
from app.models.order import Order, _utc_now_naive
from app.models.user import User
from app.permissions import MANAGE_ORDERS, has_permission, refuse_unless_can
from app.services.assignment_service import is_in_order
from app.services.bot_webhook import tell_bot
from app.services.order_notices import tell_followers
from app.services.private_files import UPLOADS, signed
from app.upload_validation import validate_image_upload, why_no_picture

logger = logging.getLogger(__name__)

UPLOAD_DIR = UPLOADS / "screenshots"
MAX_SCREENSHOTS = 20
MAX_BYTES = 10 * 1024 * 1024
CAPTION_LENGTH = OrderScreenshot.__table__.c.caption.type.length
# A picture that the bot could not show in this time is only on the web: later it is no news in the ticket.
SHOWN_FOR = timedelta(days=1)


async def refuse_unless_sees(db: AsyncSession, order: Order, user: User) -> None:
    """Its customer, the boosters who are in it, its advertiser, who reads the order too, and the admins of the orders."""
    if not (user.id in (order.customer_id, order.advertiser_id) or await is_in_order(db, order, user)):
        refuse_unless_can(user, MANAGE_ORDERS, "Access denied")


def may_delete(screenshot: OrderScreenshot, user: User) -> bool:
    return screenshot.booster_id == user.id or has_permission(user, MANAGE_ORDERS)


def refuse_unless_deletes(screenshot: OrderScreenshot, user: User) -> None:
    if not may_delete(screenshot, user):
        refuse_unless_can(user, MANAGE_ORDERS, "Only uploader or admin can delete screenshot")


async def _read(file: UploadFile) -> bytes:
    """In parts, so that a file that is too large is not read to the end."""
    content = b""
    while part := await file.read(1024 * 1024):
        content += part
        if len(content) > MAX_BYTES:
            raise HTTPException(
                status_code=413, detail=f"Image exceeds maximum allowed size of {MAX_BYTES // (1024 * 1024)} MB",
            )
    return content


async def _refuse_more(db: AsyncSession, order: Order) -> None:
    if (await count_screenshots(db, [order.id])).get(order.id, 0) >= MAX_SCREENSHOTS:
        raise HTTPException(status_code=400, detail=f"Maximum {MAX_SCREENSHOTS} screenshots per order")


async def add_screenshot(
    db: AsyncSession, order: Order, user: User, file: UploadFile, caption: str | None,
) -> OrderScreenshot:
    """Add a picture to an order. The caller commits, and then calls announce_screenshots."""
    if not await is_in_order(db, order, user):
        refuse_unless_can(user, MANAGE_ORDERS, "Only the boosters of this order or an admin can upload screenshots")
    await _refuse_more(db, order)
    content = await _read(file)
    try:
        content, extension = validate_image_upload(content, MAX_BYTES)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=why_no_picture(e))

    # Two at once could both be the last one.
    await db.execute(select(Order.id).where(Order.id == order.id).with_for_update())
    await _refuse_more(db, order)

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4()}.{extension}"
    async with aiofiles.open(UPLOAD_DIR / name, "wb") as saved:
        await saved.write(content)
    screenshot = OrderScreenshot(
        order_id=order.id, booster_id=user.id, image_url=f"/uploads/screenshots/{name}", caption=caption or None,
        discord_due=True,
    )
    db.add(screenshot)
    return screenshot


async def count_screenshots(db: AsyncSession, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        select(OrderScreenshot.order_id, func.count()).where(
            OrderScreenshot.order_id.in_(order_ids), OrderScreenshot.deleted_at.is_(None),
        ).group_by(OrderScreenshot.order_id)
    )
    return dict(rows.tuples().all())


async def delete_screenshot(db: AsyncSession, screenshot: OrderScreenshot) -> bool:
    """Delete a picture and its file, and commit. True if its message is still in Discord: the row waits for the bot."""
    in_discord = screenshot.discord_message_id is not None
    if in_discord:
        screenshot.deleted_at = _utc_now_naive()
    else:
        # Nobody saw it there. If the bot is sending it now, it hears that it is gone when it says where it is.
        await db.delete(screenshot)
    await db.commit()
    (UPLOAD_DIR / screenshot.image_url.rpartition("/")[2]).unlink(missing_ok=True)
    return in_discord


# ----------------------------------------------------------------------------------------- after the commit


async def _tell_bot(what: str, order_number: str) -> None:
    """The bot also looks by itself every minute, so a notice that fails is only logged."""
    await tell_bot(what, {"order_number": order_number})


async def announce_screenshots(
    db: AsyncSession, order: Order, background_tasks: BackgroundTasks, tell_discord: str | None,
) -> None:
    """Whoever has the order open reads its pictures again, and Discord too if it has something to do."""
    if tell_discord:
        # After the answer: Discord can take seconds, or be off.
        background_tasks.add_task(_tell_bot, tell_discord, order.order_number)
    await tell_followers(db, order, {"type": "screenshots_update", "data": {"order_id": str(order.id)}})


# --------------------------------------------------------------------------------------------- for the bot


async def waiting_for_discord(db: AsyncSession) -> dict[str, list[dict]]:
    """The pictures that Discord has not shown yet, oldest first, and the messages of the ones that were deleted."""
    new = await db.scalars(
        select(OrderScreenshot).options(
            selectinload(OrderScreenshot.booster), selectinload(OrderScreenshot.order).selectinload(Order.customer),
        ).where(
            OrderScreenshot.discord_due, OrderScreenshot.deleted_at.is_(None),
            OrderScreenshot.created_at > _utc_now_naive() - SHOWN_FOR,
        ).order_by(OrderScreenshot.created_at).limit(50)
    )
    deleted = await db.scalars(
        select(OrderScreenshot).where(OrderScreenshot.deleted_at.isnot(None)).order_by(OrderScreenshot.deleted_at).limit(50)
    )
    return {
        "new": [
            {
                "id": str(one.id), "order_number": one.order.order_number, "image_url": signed(one.image_url),
                "caption": one.caption, "booster_name": one.booster.discord_username,
                "customer_discord_id": one.order.customer.discord_id, "discord_channel_id": one.order.discord_channel_id,
                "order_created_at": one.order.created_at.isoformat(),
            }
            for one in new
        ],
        "deleted": [
            {"id": str(one.id), "channel_id": one.discord_channel_id, "message_id": one.discord_message_id}
            for one in deleted
        ],
    }
