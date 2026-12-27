"""One team for Discord and the web: who may build it, what each side reads and what each side is told."""
import asyncio
import logging

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.notification import NotificationType
from app.models.order import AssemblyStatus, BoosterRole, Order, OrderBooster, OrderBoosterStatus, _utc_now_naive
from app.models.user import User
from app.permissions import MANAGE_ORDERS, has_permission
from app.schemas.user import ROLE_LABELS
from app.services import push_service
from app.services.assembly_service import booster_share, filled_team_slots, free_roles
from app.services.auth import has_role, refuse_unless_booster
from app.services.notification_service import create_notification
from app.websocket import manager

logger = logging.getLogger(__name__)

# What team_state reads of an order.
TEAM = (
    selectinload(Order.service), selectinload(Order.customer),
    selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
    selectinload(Order.order_boosters).selectinload(OrderBooster.invited_by),
)


def is_leader(order: Order, user: User) -> bool:
    return order.booster_id == user.id and any(
        ob.booster_id == user.id and ob.role == BoosterRole.LEAD and
        ob.status in (OrderBoosterStatus.ACTIVE, OrderBoosterStatus.ACCEPTED)
        for ob in order.order_boosters
    )


def may_build(order: Order, user: User) -> bool:
    """Who invites and removes: the leader of the team, and the admins of the orders. The order has its places loaded."""
    return is_leader(order, user) or has_permission(user, MANAGE_ORDERS)


def refuse_unless_builder(order: Order, user: User) -> None:
    refuse_unless_booster(user)
    if not may_build(order, user):
        raise HTTPException(403, "Your admin account has no permission to manage orders" if has_role(user, "admin")
                            else "Only the team leader or an admin can do this")


def refuse_unless_leader(order: Order, user: User) -> None:
    """Who starts the team. An admin builds it, but does not start it. The order has its places loaded."""
    refuse_unless_booster(user)
    if not is_leader(order, user):
        raise HTTPException(403, "Only the group leader can do this")


def team_state(order: Order) -> dict:
    """The whole team of an order: the one thing Discord renders from, like roll_state for a round.

    The order comes with what TEAM loads.
    """
    places, service = order.order_boosters, order.service
    in_team = [ob for ob in places if ob.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE)]
    filled = filled_team_slots(places)
    return {
        "order_number": order.order_number,
        "required_boosters": order.required_boosters,
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
        "filled_slots": filled,
        "remaining_slots": max(0, order.required_boosters - filled),
        "is_ready": len(in_team) >= order.required_boosters,
        "role_template_override": order.role_template_override,
        "free_roles": free_roles(order, places),
        "customer_discord_id": order.customer.discord_id,
        # What the message of an invitation says of the order, whoever sends it
        "order": {
            "service_name": order.sold_as(service) or "Unknown",
            "total_gold": order.total_gold,
            "needs_price": order.needs_price,
            "paid_with_balance": order.paid_with_balance,
            "required_boosters": order.required_boosters,
            "role_breakdown": {
                role: {"required": needed, "filled": sum(ob.plays == role for ob in in_team)}
                for role, needed in order.role_template_override.items()
            } if order.role_template_override else None,
            "notes": order.notes,
            "character_name": order.character_name,
            "character_realm": order.character_realm,
            "region": order.region.value if order.region else None,
            "estimated_minutes": service.estimated_minutes if service else None,
            "payout_per_booster": booster_share(order),
        },
        "boosters": [
            {
                "id": str(ob.id),
                "booster_id": str(ob.booster_id),
                "discord_id": ob.booster.discord_id if ob.booster else None,
                "discord_username": ob.booster.discord_username if ob.booster else None,
                "role": ob.role.value,
                "plays": ob.plays,
                "status": ob.status.value,
                "invited_by": ob.invited_by.discord_username if ob.invited_by else None,
                "delivery": ob.delivery,
                "invitation_expires_at": ob.invitation_expires_at.isoformat() if ob.invitation_expires_at else None,
                # Discord tells the leader. A full team looks for nobody.
                "expiry_untold": ob.expiry_untold and order.assembly_status == AssemblyStatus.ASSEMBLING,
            }
            for ob in places
        ],
    }


async def refresh_team(db, order, *extra_ids, invitation_only=False, ended=None):
    """No personal details on the socket. Each view reads its own authorized projection.

    `ended` is an invitation that nobody can answer any more: its pop-up goes away.
    """
    if order.required_boosters <= 1:
        return
    data = {"order_id": str(order.id), "invitation_only": invitation_only}
    if ended:
        data["ended_invitation"] = str(ended)
    message = {"type": "team_update", "data": data}
    ids = select(OrderBooster.booster_id).where(OrderBooster.order_id == order.id)
    accounts = await db.scalars(select(User.discord_id).where(
        User.id.in_(ids) | User.id.in_([order.customer_id, order.booster_id, *extra_ids])
    ))
    await db.commit()  # it only read: whoever is told next can take seconds, and needs no connection
    reached = set()
    try:
        for discord_id in accounts:
            if discord_id:
                reached |= await manager.send_personal(message, discord_id)
        # The admins build teams too, from the page of the order.
        await manager.broadcast(message, audience={"admin"}, skip=reached)
    except Exception:
        logger.warning("Team session offline for %s", order.order_number)


# Pushes still on their way: asyncio only keeps a weak reference to a task. Each one holds a connection
# to the database while it waits, and a whole team can be invited at once.
_pushes: set[asyncio.Task] = set()
_a_few_pushes = asyncio.Semaphore(5)


async def _push(**notice) -> None:
    from app.database import async_session

    async with _a_few_pushes:
        try:
            async with async_session() as db:
                await push_service.send_push_notification(db=db, **notice)
                await db.commit()
        except Exception:
            logger.warning("Could not push %s", notice["tag"], exc_info=True)


async def _tell(db: AsyncSession, order: Order, user: User, title: str, message: str, url: str, live: dict) -> None:
    """A pop-up, an entry in the bell and a push, after the commit of what they tell.

    That is saved already: a notice that fails is only logged, and does not stop the others. The push
    goes on its own: the push service can take seconds, and the bot or the next roll would wait for it.
    """
    number, user_id, discord_id = order.order_number, user.id, user.discord_id

    async def save():
        async with db.begin_nested():
            await create_notification(db, user_id, NotificationType.BOOSTER_ASSIGNED, title, message, order.id)
        await db.commit()

    for send in (save, lambda: manager.send_personal(live, discord_id)):
        try:
            await send()
        except Exception:
            logger.warning("Could not give a notice of %s", number, exc_info=True)
    push = asyncio.create_task(_push(user_id=user_id, title=title, body=message, url=url, tag=f"team-{number}"))
    _pushes.add(push)
    push.add_done_callback(_pushes.discard)


async def tell_invited(db: AsyncSession, order: Order, slot: OrderBooster, guest: User, sender: User) -> None:
    """Whoever was invited finds out on the web, wherever the invitation was sent from."""
    minutes = round((slot.invitation_expires_at - _utc_now_naive()).total_seconds() / 60)
    await _tell(
        db, order, guest, "Team Invitation",
        f"{sender.discord_username} invites you to order {order.order_number} as {ROLE_LABELS[slot.role.value]}. "
        f"You have {minutes} minute{'s' if minutes != 1 else ''} to answer in Assigned.",
        "/booster/assigned",
        {"type": "team_invitation", "data": {
            "order_id": str(order.id), "order_number": order.order_number, "invitation_id": str(slot.id),
            "invited_by": sender.discord_username, "role": slot.role.value,
            "invitation_expires_at": slot.invitation_expires_at.isoformat(),
        }},
    )


async def tell_leader(db: AsyncSession, order: Order, leader: User) -> None:
    """Whoever won the roll of a team has nothing to accept: without this, the order only leaves their list."""
    missing = order.required_boosters - 1
    await _tell(
        db, order, leader, "You Lead a Team",
        f"You won the roll for order {order.order_number}. "
        f"Invite {missing} more booster{'s' if missing > 1 else ''} in My Orders to start it.",
        "/booster/orders",
        {"type": "team_lead", "data": {
            "order_id": str(order.id), "order_number": order.order_number, "required_boosters": order.required_boosters,
        }},
    )


async def notify_team(number: str, action: str, **fields):
    """Tell the bot that a team changed. A notice that does not arrive is not repeated: the bot reads the teams too."""
    settings = get_settings()
    if not settings.bot_webhook_url:
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{settings.bot_webhook_url}/webhook/team-update",
                headers={"X-Bot-Key": settings.bot_api_key},
                json={"order_number": number, "action": action, **fields},
            )
            response.raise_for_status()
    except httpx.HTTPError:
        logger.warning("Discord team update unavailable for %s (%s)", number, action)
