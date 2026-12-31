"""One team for Discord and the web: who may build it, what each side reads and what each side is told."""
import logging
from typing import Awaitable

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.notification import NotificationType
from app.models.order import (
    FORMER_BOOSTER_STATUSES, AssemblyStatus, BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
    _utc_now_naive,
)
from app.models.service import Service
from app.models.user import User
from app.permissions import MANAGE_ORDERS, has_permission, refuse_unless_can
from app.schemas.user import ROLE_LABELS
from app.services.admin_notices import Discord, tell_admins
from app.services.assembly_service import IN_TEAM, booster_share, filled_team_slots, free_roles
from app.services.auth import refuse_unless_booster
from app.services.bot_webhook import tell_bot, tell_ticket
from app.services.notification_service import (
    create_notification, notify_booster_assigned, notify_order_status_change, notify_payment_again,
    send_discord_notification,
)
from app.services.push_service import push_soon
from app.websocket import manager
from app.wording import counted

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
    if not is_leader(order, user):
        refuse_unless_can(user, MANAGE_ORDERS, "Only the team leader or an admin can do this")


def refuse_unless_admin(user: User) -> None:
    """Who chooses another leader, and changes a team that plays."""
    refuse_unless_booster(user)
    refuse_unless_can(user, MANAGE_ORDERS)


def refuse_unless_replacer(order: Order, user: User) -> None:
    """Who takes somebody out: whoever builds the team, and once the order has started only an admin."""
    refuse_unless_builder(order, user)
    if order.status == OrderStatus.IN_PROGRESS and not has_permission(user, MANAGE_ORDERS):
        raise HTTPException(403, "Once the order has started, only an admin can take somebody out")


def refuse_unless_leader(order: Order, user: User) -> None:
    """Who starts the team. An admin builds it, but does not start it. The order has its places loaded."""
    refuse_unless_booster(user)
    if not is_leader(order, user):
        raise HTTPException(403, "Only the team leader can do this")


def building_until(order: Order) -> str | None:
    """Until when the team can be built. None: no time runs, because nobody is missing or nobody builds it."""
    if order.status != OrderStatus.CONFIRMED or order.assembly_status != AssemblyStatus.ASSEMBLING:
        return None
    return order.assembly_timeout_at.isoformat() if order.assembly_timeout_at else None


def team_state(order: Order) -> dict:
    """The whole team of an order: the one thing Discord renders from, like roll_state for a round.

    The order comes with what TEAM loads.
    """
    places, service = order.order_boosters, order.service
    in_team = [ob for ob in places if ob.status in IN_TEAM]
    filled = filled_team_slots(places)
    return {
        "order_number": order.order_number,
        "created_at": order.created_at.isoformat(),  # a channel that is older is not of this order
        "status": order.status.value,
        # Without one, nobody opened its ticket: a ticket that somebody closes by hand is still here
        "discord_channel_id": order.discord_channel_id,
        "started_at": order.started_at.isoformat() if order.started_at else None,
        "required_boosters": order.required_boosters,
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
        "assembly_timeout_at": building_until(order),
        "filled_slots": filled,
        "remaining_slots": max(0, order.required_boosters - filled),
        "is_ready": len(in_team) >= order.required_boosters,
        "role_template_override": order.role_template_override,
        "free_roles": free_roles(order, places),
        "customer_discord_id": order.customer.discord_id,
        # What the message of an invitation says of the order, whoever sends it
        "order": {
            "service_name": order.sold_as(service),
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
            "region": order.region.value,
            "faction": order.faction.value,
            "scheduled_for": order.scheduled_for.isoformat() if order.scheduled_for else None,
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
                # Whoever left was in the team, or was only invited
                "joined": ob.accepted_at is not None,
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


async def tell(
    db: AsyncSession, order: Order, user: User, title: str, message: str, url: str, live: dict | None = None,
    kind: NotificationType = NotificationType.BOOSTER_ASSIGNED, *,
    tasks: BackgroundTasks | None = None, status: str | None = None,
) -> None:
    """A pop-up, an entry in the bell and a push, after the commit of what they tell.

    That is saved already: a notice that fails is only logged, and does not stop the others. The push
    goes on its own: the push service can take seconds, and the bot or the next roll would wait for it.
    `live` is the message of a pop-up with a button of its own. The others are like any notice.
    With `tasks` they read it in Discord too, with the look of `status`. The bot tells the teams by itself.
    """
    number, user_id, discord_id = order.order_number, user.id, user.discord_id
    live = live or {"type": "notification", "data": {
        "notification_type": kind.value, "title": title, "message": message, "order_number": number,
        "order_id": str(order.id),
    }}

    async def save():
        async with db.begin_nested():
            await create_notification(db, user_id, kind, title, message, order.id)
        await db.commit()

    for send in (save, lambda: manager.send_personal(live, discord_id)):
        try:
            await send()
        except Exception:
            logger.warning("Could not give a notice of %s", number, exc_info=True)
    push_soon(user_id=user_id, title=title, body=message, url=url, tag=f"team-{number}")
    if tasks is not None:
        tasks.add_task(
            send_discord_notification, discord_id=discord_id, title=title, message=message, order_number=number,
            status=status, url=url,
        )


async def tell_invited(db: AsyncSession, order: Order, slot: OrderBooster, guest: User, sender: User) -> None:
    """Whoever was invited finds out on the web, wherever the invitation was sent from."""
    minutes = round((slot.invitation_expires_at - _utc_now_naive()).total_seconds() / 60)
    await tell(
        db, order, guest, "Team Invitation",
        f"{sender.discord_username} invites you to order {order.order_number} as {ROLE_LABELS[slot.role.value]}. "
        f"You have {counted(minutes, 'minute')} to answer in My Orders.",
        MY_ORDERS,
        {"type": "team_invitation", "data": {
            "order_id": str(order.id), "order_number": order.order_number, "invitation_id": str(slot.id),
            "invited_by": sender.discord_username, "role": slot.role.value,
            "invitation_expires_at": slot.invitation_expires_at.isoformat(),
        }},
    )


async def tell_leader(db: AsyncSession, order: Order, leader: User, *, chosen: bool = False) -> None:
    """Whoever leads a team has nothing to accept: without this, the order only leaves their list.

    They won its roll, or an admin has chosen them to go on with the team that there is: then the order
    comes with its places.
    """
    missing = order.required_boosters - (filled_team_slots(order.order_boosters) if chosen else 1)
    todo = f"Invite {counted(missing, 'more booster')} in My Orders to start it." if missing \
        else "It is complete: start it in My Orders."
    await tell(
        db, order, leader, "You Lead a Team",
        (f"An admin chose you to lead the team of order {order.order_number}. " if chosen
         else f"You won the roll for order {order.order_number}. ") + todo,
        MY_ORDERS,
        {"type": "team_lead", "data": {
            "order_id": str(order.id), "order_number": order.order_number, "required_boosters": order.required_boosters,
            **({"missing": missing} if chosen else {}),
        }},
    )


MY_ORDERS = "/booster/orders"

# What the leader reads of what somebody else did to their team, or with it.
LEADER_READS = {
    "accept": "{name} accepted the invitation to order {number}.",
    "decline": "{name} declined the invitation to order {number}.",
    "expire": "{name} did not answer the invitation to order {number} in time.",
    "leave": "{name} left the team of order {number}.",
    "remove": "An admin took {name} out of the team of order {number}.",
    "time": "The team of order {number} has {minutes} more minutes.",
    "fewer": "The team of order {number} can start with {boosters} boosters, and the gold is split among them.",
    "back": "Order {number} is back to building its team.",
}


def _notices(
    order: Order, action: str, changed: OrderBooster | None, by: User | None, old: User | None, minutes: int | None,
) -> list[tuple[User, str, str, NotificationType]]:
    """Who hears what of a change in a team, except its new leader and the customer. The order comes with its places."""
    number, info = order.order_number, NotificationType.PROGRESS_UPDATE
    team = [ob for ob in order.order_boosters if ob.status in IN_TEAM]
    leader = next((ob.booster for ob in team if ob.booster_id == order.booster_id), None)
    if action == "back" and order.status == OrderStatus.PENDING:
        text = f"Order {number} waits for its payment. Its team goes on when it is paid."
        return [(ob.booster, "Team Update", text, info) for ob in team]
    if action == "cancel":
        text = f"Order {number} was cancelled, and its team is closed."
        return [(ob.booster, "Order Cancelled", text, NotificationType.ORDER_CANCELLED) for ob in team]

    notices = []
    was_member = changed and changed.accepted_at is not None
    out = old if action == "lead" else changed.booster if action == "remove" and was_member else None
    if out:
        text = f"You are out of the team of order {number}, so you are not paid for it."
        notices.append((out, "Out of the Team", text, info))
    if action == "lead":
        # Whoever this change chose: another admin may have changed it again already
        text = f"{changed.booster.discord_username} leads the team of order {number} now."
        notices += [(ob.booster, "Team Update", text, info) for ob in team if ob is not changed]

    # While the order waits for its payment, or plays, the leader has nothing to do about it.
    known = action == "remove" and (by.id == order.booster_id or not was_member)
    if action in LEADER_READS and leader and order.status == OrderStatus.CONFIRMED and not known:
        text = LEADER_READS[action].format(
            name=changed.booster.discord_username if changed else None, number=number, minutes=minutes,
            boosters=order.required_boosters,
        )
        if order.assembly_status == AssemblyStatus.READY:
            notices.append((leader, "Team Complete", f"{text} The team is complete: start it in My Orders.", info))
        else:
            count = f"{len(team)} of {order.required_boosters} boosters are in the team."
            notices.append((leader, "Team Update", f"{text} {count}", info))
    return notices


async def announce_team(
    db: AsyncSession, order: Order, action: str, place: OrderBooster | None = None, *,
    by: User | None = None, old: User | None = None, minutes: int | None = None, tasks: BackgroundTasks | None = None,
) -> None:
    """After the commit: everybody on the web hears what changed in a team, wherever it was done.

    `place` is the one that changed, `by` whoever changed it, and `old` whoever led before. Discord hears the same
    with notify_team, or has done it itself. The customer also hears there who leads their team and that it starts: with
    `tasks`, after the answer.
    """
    if order.required_boosters <= 1:
        return
    # Whoever had to answer has nothing to answer now, and their pop-up goes away.
    if action in ("cancel", "back", "fewer"):
        await _end_invitations(db, order)
    await refresh_team(db, order, *([place.booster_id] if place else []), ended=place.id if place else None)

    order = await db.scalar(
        select(Order).where(Order.id == order.id).options(*TEAM).execution_options(populate_existing=True)
    )
    changed = next((ob for ob in order.order_boosters if place and ob.id == place.id), None)
    if place and not changed:
        await db.commit()
        return  # invited again meanwhile, which deletes that place: what is told now is the new invitation
    for user, title, message, kind in _notices(order, action, changed, by, old, minutes):
        await tell(db, order, user, title, message, MY_ORDERS, kind=kind)
    if action == "lead":
        await tell_leader(db, order, changed.booster, chosen=True)
        await tell_customer(db, order, notify_booster_assigned(db, order, changed.booster.discord_username, tasks))
    elif action == "start":
        await tell_customer(db, order, notify_order_status_change(
            db, order, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS, order.sold_as(order.service), tasks=tasks,
        ))
    await db.commit()  # it only read: whoever is told next can take seconds, and needs no connection


async def announce_status(
    db: AsyncSession, order: Order, before: OrderStatus, tasks: BackgroundTasks, *, by_the_bot: bool = False,
    now: OrderStatus | None = None,
) -> None:
    """After the commit: the payment came, somebody started the order by hand, or it went back to its team.

    Every route that changes the status of an order calls it, unless the order ends (announce_end) or the change names its
    booster (announce_booster). The customer hears that they paid, that it starts and that it waits for its payment again, with
    its ticket, and nothing when it only goes back before the start: its booster does. `by_the_bot`: it starts what is paid, opens the ticket
    and writes to the booster in Discord with it. `now`: what is told, if the order has gone on since.
    """
    now = now or order.status
    if now == before:
        return
    if order.raid_run_id:
        from app.services import raid_notices, raid_seats  # they import what imports this module

        await raid_notices.tell_reserved(db, order, tasks)  # a seat goes nowhere else on its own
        await raid_seats.seat_changed(db, order, tasks)
        return
    if (before, now) == (OrderStatus.PENDING, OrderStatus.CONFIRMED):
        await tell_customer(db, order, notify_order_status_change(db, order, before, now, tasks=tasks))
    elif now == OrderStatus.PENDING:
        from app.services.order_notices import open_payment_ticket  # it imports this module

        await tell_customer(db, order, notify_payment_again(db, order, tasks))
        name = order.sold_as(await db.get(Service, order.service_id) if order.service_id else None)
        tasks.add_task(open_payment_ticket, db, order, name, again=True)
    elif now == OrderStatus.IN_PROGRESS and order.booster_id:
        await tell_customer(db, order, notify_order_status_change(db, order, before, order.status, tasks=tasks))
        booster = await db.get(User, order.booster_id)
        await tell(
            db, order, booster, "Order Started",
            f"Order {order.order_number} is in progress now. Follow it in My Orders.", MY_ORDERS,
            kind=NotificationType.ORDER_IN_PROGRESS, tasks=None if by_the_bot else tasks, status=OrderStatus.IN_PROGRESS.value,
        )
        if not by_the_bot and order.required_boosters == 1:
            tasks.add_task(tell_ticket, order.order_number, booster.discord_id)
    elif (before, now) == (OrderStatus.IN_PROGRESS, OrderStatus.CONFIRMED) and order.booster_id and order.required_boosters == 1:
        await tell(  # nobody else starts it (state_machine.sent_back)
            db, order, await db.get(User, order.booster_id), "Order Taken Back",
            f"An admin took order {order.order_number} back: it is not in progress any more. It is still yours: start it again in "
            "My Orders.",
            MY_ORDERS, kind=NotificationType.PROGRESS_UPDATE, tasks=tasks, status="progress_update",
        )
    await db.commit()
    # The hour of the leader runs from when it is confirmed. Before the roll there is no team to tell.
    if order.required_boosters > 1 and order.booster_id and order.status in (OrderStatus.PENDING, OrderStatus.CONFIRMED):
        await announce_team(db, order, "back")
        tasks.add_task(notify_team, order.order_number, "back")


async def tell_customer(db: AsyncSession, order: Order, notice: Awaitable) -> None:
    """The change is saved: a notice that fails is only logged."""
    number = order.order_number
    try:
        async with db.begin_nested():
            await notice
    except Exception:
        logger.warning("Could not tell the customer about %s", number, exc_info=True)


async def _end_invitations(db: AsyncSession, order: Order) -> None:
    """The pop-ups of the invitations that ended with the team, each one to whoever had it."""
    ended = await db.execute(
        select(OrderBooster.id, User.discord_id).join(User, User.id == OrderBooster.booster_id).where(
            OrderBooster.order_id == order.id, OrderBooster.status.in_(FORMER_BOOSTER_STATUSES),
            OrderBooster.accepted_at.is_(None),
        )
    )
    for place_id, discord_id in ended.all():
        try:
            await manager.send_personal({"type": "team_update", "data": {
                "order_id": str(order.id), "invitation_only": True, "ended_invitation": str(place_id),
            }}, discord_id)
        except Exception:
            logger.warning("Team session offline for %s", order.order_number)


async def tell_late_teams(db: AsyncSession) -> None:
    """One pass: the leader and the admins hear on the web that the time to build a team ran out. Once each time.

    The bot tells Discord on its own (/assembly/timed-out), so neither side hides it from the other.
    """
    late = (
        Order.status == OrderStatus.CONFIRMED, Order.assembly_status == AssemblyStatus.ASSEMBLING,
        Order.assembly_timeout_at < _utc_now_naive(), Order.timeout_told_at.is_(None),
    )
    # Plain ids: a rollback expires every object of the session.
    for order_id in (await db.scalars(select(Order.id).where(*late).order_by(Order.assembly_timeout_at))).all():
        try:
            # If somebody else holds the row the team is changing: the next pass looks again.
            order = await db.scalar(
                select(Order).where(Order.id == order_id, *late).options(*TEAM)
                .with_for_update(skip_locked=True).execution_options(populate_existing=True)
            )
            if order is None:
                await db.rollback()
                continue
            order.timeout_told_at = _utc_now_naive()
            await db.commit()

            filled = filled_team_slots(order.order_boosters)
            choices = "give it more time, change the leader or let it start with fewer" if filled > 1 \
                else "give it more time or change the leader"
            message = (
                f"The time to build the team of order {order.order_number} ran out with {filled} of "
                f"{order.required_boosters} boosters. An admin can {choices}."
            )
            title, leader = "Team Not Complete", next(
                (ob.booster for ob in order.order_boosters if ob.booster_id == order.booster_id), None,
            )
            if leader:
                await tell(db, order, leader, title, message, MY_ORDERS, kind=NotificationType.PROGRESS_UPDATE)
            await tell_admins(  # Discord: /assembly/timed-out, in the ticket of the team or in the channel of the admins
                db, MANAGE_ORDERS, title, message, f"/admin/orders/{order.id}", discord=Discord.ELSEWHERE, order=order, but=leader,
            )
        except Exception:
            await db.rollback()
            logger.error("Could not tell that the time of the team of %s ran out", order_id, exc_info=True)


async def notify_team(number: str, action: str, **fields):
    """Tell the bot that a team changed. A notice that does not arrive is not repeated: the bot reads the teams too."""
    await tell_bot("team-update", {"order_number": number, "action": action, **fields})
