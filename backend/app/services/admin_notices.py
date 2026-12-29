"""What only the admins are told, and the one function that says it: in their bell, on their phone and in Discord.

In Discord it is said once, where all of them read it and see who takes care of it: in the ticket of the order, if its customer
reads it there too, and if not in the channel of their alerts (SLA_ALERT_CHANNEL_ID, or AUDIT_LOG_CHANNEL_ID). The table of who
hears what is in docs/superpowers/specs/2026-12-26-coherencia-bot-design.md, and tests/test_who_hears.py goes through it.
"""
from enum import Enum

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import NotificationType
from app.models.order import Order
from app.models.user import User
from app.permissions import has_permission
from app.services.bot_webhook import tell_bot
from app.services.notification_service import in_the_bell, send_discord_notification
from app.services.push_service import push_soon


class Discord(Enum):
    """Where Discord says a notice for the admins. Every one has to choose: a new one cannot forget it."""
    CHANNEL = "channel"  # or the ticket of the order, with `in_ticket`
    PRIVATE = "private"  # to each one of them
    ELSEWHERE = "elsewhere"  # the bot says it in another way, with more in it. Whoever chooses this writes which one


async def admins_who_can(db: AsyncSession, permission: str) -> list[User]:
    """Who hears of something that needs an admin: only the ones who can do it."""
    admins = await db.scalars(select(User).where(User.roles.contains(["admin"]), User.is_banned.is_(False)))
    return [user for user in admins if has_permission(user, permission)]


async def tell_admins(
    db: AsyncSession, permission: str, title: str, message: str, url: str, *, discord: Discord,
    tasks: BackgroundTasks | None = None, kind: NotificationType = NotificationType.PROGRESS_UPDATE, order: Order | None = None,
    call: bool = False, in_ticket: str | None = None, status: str | None = None, first: dict | None = None, push: bool = True,
    but: User | None = None,
) -> None:
    """After the commit of what it tells: a notice that fails is only logged, and Discord hears it after the answer (`tasks`).

    `url` is the page that the three open. `call` mentions the admins in Discord: somebody cannot go on until one of them does
    something. `in_ticket` is the text for the ticket of the order, which its customer reads: without a ticket, the channel has
    `message`. If `message` has a list, the pop-up and the phone only say its first line. `status` is the look of a private message,
    `first` a live message of its own for the open pages, before the one of the bell, and `but` who hears it in another way.
    """
    number = order.order_number if order else None
    admins = [admin for admin in await admins_who_can(db, permission) if not but or admin.id != but.id]
    await db.commit()  # it only read: what comes next can take seconds, and needs no connection
    short = message.partition("\n")[0]
    for admin in admins:
        await in_the_bell(db, admin, kind, title, message, order=order, url=url, first=first, short=short)
        if push:
            push_soon(user_id=admin.id, title=title, body=short, url=url, tag=f"admin-{number or title}")
        if discord is Discord.PRIVATE:
            tasks.add_task(
                send_discord_notification, discord_id=admin.discord_id, title=title, message=message, order_number=number,
                status=status or kind.value, url=url,
            )
    if discord is Discord.CHANNEL:
        ticket = order.discord_channel_id if order and in_ticket else None
        tasks.add_task(tell_bot, "admin-notice", {
            "title": title, "message": message, "url": url, "order_number": number, "call_admins": call,
            "ticket": {"channel_id": ticket, "message": in_ticket} if ticket else None,
        })
