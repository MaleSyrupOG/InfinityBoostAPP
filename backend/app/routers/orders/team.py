"""Web actions for a roll winner, the admins and the people they invite."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.order import AssemblyStatus, BoosterRole, Order, OrderStatus
from app.models.user import User
from app.permissions import MANAGE_ORDERS, has_permission, refuse_unless_can, said_its_gold, who_does_not_do_it, writes_gold
from app.schemas.user import GameRole
from app.services.assembly_service import NotEligibleError, assembly_service, free_roles, open_orders, problem_of, why_not_join
from app.services.auth import get_booster_or_admin, has_role
from app.services.roll_service import change_leader
from app.services.team_sync import (
    TEAM, announce_team, building_until, is_leader, may_build, notify_team, refresh_team, refuse_unless_admin,
    refuse_unless_builder, refuse_unless_leader, refuse_unless_replacer, tell_invited,
)

router = APIRouter()


class Invitation(BaseModel):
    booster_id: UUID
    role: GameRole


class NewLeader(BaseModel):
    booster_id: UUID
    role: GameRole | None = None  # of somebody who is not in the team. Without one, the role of the old leader


BUILDING = (OrderStatus.CONFIRMED,)
OPEN = (OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS)


async def _order(db, order_id, *, lock_if=None):
    """The order with its team. To change it, `lock_if` says in which states of the order that can be done."""
    query = select(Order).where(Order.id == order_id).options(*TEAM)
    order = await db.scalar(query.with_for_update() if lock_if else query)
    if not order or order.required_boosters < 2:
        raise HTTPException(404, "Team order not found")
    if lock_if and order.status not in lock_if:
        raise HTTPException(409, "This team is closed")
    return order


@router.get("/{order_id}/team")
async def get_team(
    order_id: UUID, search: str = Query("", max_length=60),
    user: User = Depends(get_booster_or_admin), db: AsyncSession = Depends(get_db),
):
    order = await _order(db, order_id)
    active = [ob for ob in order.order_boosters if ob.holds_place]
    builds, admin = may_build(order, user), has_permission(user, MANAGE_ORDERS)
    if not builds and not any(ob.booster_id == user.id for ob in active):
        refuse_unless_can(user, MANAGE_ORDERS, "Not a member of this team")
    candidates, cannot_join = [], None
    has_room = order.assembly_status == AssemblyStatus.ASSEMBLING and len(active) < order.required_boosters
    # An admin can also give a full team to somebody else.
    if builds and (has_room or admin and order.status in OPEN):
        excluded = [ob.booster_id for ob in active] + [order.customer_id]
        if order.advertiser_id:
            excluded.append(order.advertiser_id)
        query = select(User).where(
            User.id.notin_(excluded), User.is_banned.is_(False),
            User.roles.contains(["booster"]),
        )
        if search.strip():
            query = query.where(User.discord_username.icontains(search.strip(), autoescape=True))
        query = query.order_by(User.is_available.desc(), User.discord_username, User.id).limit(40)
        found = (await db.scalars(query)).all()
        out = await who_does_not_do_it(db, order, *filter(writes_gold, found))
        if user.id in (one.id for one in found):
            cannot_join = said_its_gold("You") if user.id in out else why_not_join(order.order_boosters, user)
        found = [one for one in found if one.id not in out and not (cannot_join and one.id == user.id)]
        busy = await open_orders(db, [u.id for u in found])
        candidates = [
            {"id": u.id, "name": u.discord_username, "available": u.is_available, "roles": u.wow_roles or [],
             "open_orders": busy[u.id]}
            for u in found
        ]
    return {
        "leader": is_leader(order, user), "manager": builds, "admin": admin,
        "status": order.assembly_status, "required": order.required_boosters, "free": free_roles(order, active),
        "deadline": building_until(order),
        "candidates": candidates,
        "cannot_join": cannot_join,  # why whoever asks is not one of them, if they would be
        "members": [{
            "id": ob.id, "booster_id": ob.booster_id, "name": ob.booster.discord_username,
            "role": ob.role, "plays": ob.plays, "status": ob.status,
            "mine": ob.booster_id == user.id,
            # Only for whoever can do something about it
            "delivery": ob.delivery if builds else None,
            "problem": problem_of(ob) if builds else None,
        } for ob in sorted(active, key=lambda x: (x.role != BoosterRole.LEAD, x.invited_at))],
    }


@router.post("/{order_id}/team/invite")
async def invite(
    order_id: UUID, data: Invitation, tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin), db: AsyncSession = Depends(get_db),
):
    order = await _order(db, order_id, lock_if=BUILDING)
    refuse_unless_builder(order, user)
    target = await db.get(User, data.booster_id)
    if not target or not has_role(target, "booster") or target.is_banned:
        raise HTTPException(400, "Choose an eligible booster")
    try:
        member = await assembly_service.invite_booster(
            db, order, target, BoosterRole(data.role),
            timeout_minutes=order.service.invitation_timeout_minutes if order.service else None, invited_by=user,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await refresh_team(db, order, target.id, invitation_only=True)
    await tell_invited(db, order, member, target, user)
    tasks.add_task(
        notify_team, order.order_number, "invite", discord_id=target.discord_id, member_id=str(member.id),
    )
    return {"id": member.id, "status": member.status}


@router.post("/{order_id}/team/{member_id}/{action}")
async def respond(
    order_id: UUID, member_id: UUID, action: Literal["accept", "decline", "remove", "leave"],
    tasks: BackgroundTasks, user: User = Depends(get_booster_or_admin), db: AsyncSession = Depends(get_db),
):
    order = await _order(db, order_id, lock_if=OPEN if action == "remove" else BUILDING)
    ob = next((slot for slot in order.order_boosters if slot.id == member_id), None)
    if not ob:
        raise HTTPException(404, "Invitation no longer exists")
    if action == "remove":
        refuse_unless_replacer(order, user)
    elif ob.booster_id != user.id:
        raise HTTPException(403, "This invitation belongs to another booster")
    discord_id = ob.booster.discord_id
    try:
        if action == "accept":
            await assembly_service.accept_invitation(db, ob, order=order)
        elif action == "decline":
            await assembly_service.decline_invitation(db, ob)
        elif order.status == OrderStatus.IN_PROGRESS:
            await assembly_service.replace_member(db, order, ob.booster, user)
        else:
            await assembly_service.remove_booster(db, order, ob.booster_id)
    except NotEligibleError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await announce_team(db, order, action, ob, by=user)
    tasks.add_task(
        notify_team, order.order_number, action, discord_id=discord_id, member_id=str(member_id), by=user.discord_id,
    )
    return {"status": order.assembly_status}


@router.post("/{order_id}/team/leader")
async def set_leader(
    order_id: UUID, data: NewLeader, tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin), db: AsyncSession = Depends(get_db),
):
    """An admin gives the team to somebody else, of the team or not, before or after the start."""
    refuse_unless_admin(user)
    order = await _order(db, order_id, lock_if=OPEN)
    target = await db.get(User, data.booster_id)
    if not target:
        raise HTTPException(404, "Booster not found")
    try:
        place, old = await change_leader(db, order, target, data.role, user)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await announce_team(db, order, "lead", place, by=user, old=old, tasks=tasks)
    tasks.add_task(
        notify_team, order.order_number, "lead", discord_id=target.discord_id, member_id=str(place.id), by=user.discord_id,
    )
    return {"status": order.assembly_status}


@router.post("/{order_id}/team/start")
async def start_team(
    order_id: UUID, tasks: BackgroundTasks, user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    order = await _order(db, order_id, lock_if=BUILDING)
    refuse_unless_leader(order, user)
    try:
        await assembly_service.start_order(db, order, user.id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await announce_team(db, order, "start", tasks=tasks)
    tasks.add_task(notify_team, order.order_number, "start")
    return {"status": order.status, "current_step": order.current_step}
