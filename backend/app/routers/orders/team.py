"""Web actions for a roll winner, the admins and the people they invite."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.order import AssemblyStatus, BoosterRole, Order, OrderStatus
from app.models.user import User, UserRole
from app.schemas.user import GameRole
from app.services.assembly_service import NotEligibleError, assembly_service, free_roles, open_orders
from app.services.auth import get_booster_or_admin, has_role
from app.services.team_sync import (
    TEAM, is_leader, may_build, notify_team, refresh_team, refuse_unless_builder, tell_invited,
)

router = APIRouter()


class Invitation(BaseModel):
    booster_id: UUID
    role: GameRole


async def _order(db, order_id, *, lock=False):
    query = select(Order).where(Order.id == order_id).options(*TEAM)
    order = await db.scalar(query.with_for_update() if lock else query)
    if not order or order.required_boosters < 2:
        raise HTTPException(404, "Group order not found")
    if lock and order.status != OrderStatus.CONFIRMED:
        raise HTTPException(409, "Group assembly is closed")
    return order


def _require_leader(order, user):
    if not is_leader(order, user):
        raise HTTPException(403, "Only the group leader can do this")


@router.get("/{order_id}/team")
async def get_team(
    order_id: UUID, search: str = Query("", max_length=60),
    user: User = Depends(get_booster_or_admin), db: AsyncSession = Depends(get_db),
):
    order = await _order(db, order_id)
    active = [ob for ob in order.order_boosters if ob.holds_place]
    builds = may_build(order, user)
    if not builds and not has_role(user, "admin") and not any(ob.booster_id == user.id for ob in active):
        raise HTTPException(403, "Not a member of this team")
    candidates = []
    if builds and order.assembly_status == AssemblyStatus.ASSEMBLING and len(active) < order.required_boosters:
        excluded = [ob.booster_id for ob in active] + [order.customer_id]
        if order.advertiser_id:
            excluded.append(order.advertiser_id)
        query = select(User).where(
            User.id.notin_(excluded), User.is_banned.is_(False),
            or_(User.role == UserRole.BOOSTER, User.roles.contains(["booster"])),
        )
        if search.strip():
            query = query.where(User.discord_username.icontains(search.strip(), autoescape=True))
        query = query.order_by(User.is_available.desc(), User.discord_username, User.id).limit(40)
        found = (await db.scalars(query)).all()
        busy = await open_orders(db, [u.id for u in found])
        candidates = [
            {"id": u.id, "name": u.discord_username, "available": u.is_available, "roles": u.wow_roles or [],
             "open_orders": busy[u.id]}
            for u in found
        ]
    return {
        "leader": is_leader(order, user), "manager": builds,
        "status": order.assembly_status, "required": order.required_boosters, "free": free_roles(order, active),
        "candidates": candidates,
        "members": [{
            "id": ob.id, "name": ob.booster.discord_username, "role": ob.role, "plays": ob.plays, "status": ob.status,
            "mine": ob.booster_id == user.id,
            # Only for whoever can do something about it
            "delivery": ob.delivery if builds else None,
        } for ob in sorted(active, key=lambda x: (x.role != BoosterRole.LEAD, x.invited_at))],
    }


@router.post("/{order_id}/team/invite")
async def invite(
    order_id: UUID, data: Invitation, tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin), db: AsyncSession = Depends(get_db),
):
    order = await _order(db, order_id, lock=True)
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
    order = await _order(db, order_id, lock=True)
    ob = next((slot for slot in order.order_boosters if slot.id == member_id), None)
    if not ob:
        raise HTTPException(404, "Invitation no longer exists")
    if action == "remove":
        refuse_unless_builder(order, user)
    elif ob.booster_id != user.id:
        raise HTTPException(403, "This invitation belongs to another booster")
    if ob.role == BoosterRole.LEAD or order.assembly_status not in (AssemblyStatus.ASSEMBLING, AssemblyStatus.READY):
        raise HTTPException(409, "Group membership cannot be changed")
    target_id, discord_id = ob.booster_id, ob.booster.discord_id
    try:
        if action == "accept":
            await assembly_service.accept_invitation(db, ob, order=order)
        elif action == "decline":
            await assembly_service.decline_invitation(db, ob)
        else:
            await assembly_service.remove_booster(db, order, target_id)
    except NotEligibleError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await refresh_team(db, order, target_id, ended=member_id)
    tasks.add_task(notify_team, order.order_number, action, discord_id=discord_id, member_id=str(member_id))
    return {"status": order.assembly_status}


@router.post("/{order_id}/team/start")
async def start_team(
    order_id: UUID, tasks: BackgroundTasks, user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    order = await _order(db, order_id, lock=True)
    _require_leader(order, user)
    try:
        await assembly_service.start_order(db, order, user.id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await refresh_team(db, order)
    tasks.add_task(notify_team, order.order_number, "start")
    return {"status": order.status, "current_step": order.current_step}
