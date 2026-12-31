"""Admin user management endpoints."""

import logging
import re

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select, or_
from uuid import UUID

from app.database import get_db
from app.models.audit import AuditAction
from app.models.marketing import Affiliate
from app.models.order import Order
from app.models.user import User, UserRole
from app.owner import is_owner, refuse_to_touch
from app.schemas.user import AdminUserUpdate, BoosterToChoose, UserResponse
from app.services.accounts import (
    DELETED_USER, applications_shown, delete_account, end_sessions, forget_copies, has_history, hold_back_the_sync, lock_account,
    sign_out_everywhere,
)
from app.services.audit_service import log_audit_event, log_user_event
from app.services.auth import has_role, roles_of
from app.services.bot_webhook import has_bot, tell_bot
from app.services.collected_orders import what_they_have
from app.services.order_service import balances_of
from app.services.still_open import what_is_open
from app.permissions import ALL_PERMISSIONS, require_permission, MANAGE_USERS, MANAGE_ORDERS
from app.websocket import manager
from app.wording import category_name

logger = logging.getLogger("app")

router = APIRouter()


class AffiliateAccount(BaseModel):
    balance: int
    owes: int  # of the commissions that were taken back after they had spent them


class ListedUser(UserResponse):
    affiliate: AffiliateAccount | None = None  # none: they are not one


@router.get("/users", response_model=list[ListedUser])
async def list_users(
    role: UserRole | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """List all users."""
    query = select(User).where(User.deleted_at.is_(None))
    if role:
        query = query.where(User.roles.contains([role]))
    query = query.order_by(User.created_at.desc(), User.id)
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    users = result.scalars().all()

    affiliates = {who: AffiliateAccount(balance=balance, owes=owes) for who, balance, owes in await db.execute(
        select(Affiliate.user_id, Affiliate.available_balance, Affiliate.owes).where(Affiliate.user_id.in_([u.id for u in users])))}
    return [ListedUser.model_validate(u).model_copy(update={"affiliate": affiliates.get(u.id)}) for u in users]


async def _account(db: AsyncSession, user_id: UUID) -> User:
    """What stays of somebody who was deleted is no account."""
    user = await db.scalar(select(User).where(User.id == user_id, User.deleted_at.is_(None)))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


class UpdatedUser(UserResponse):
    # Whether Discord has the new roles too: if it does not, they go back to what it says in some minutes. None: there was
    # nothing to change there.
    roles_in_discord: bool | None = None
    has_gold: str | None = None  # what an advertiser who is not one any more still has of the customers, and owes


@router.patch("/users/{user_id}", response_model=UpdatedUser)
async def update_user(
    user_id: UUID,
    data: AdminUserUpdate,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Update user role or details (admin only). Who is an admin is decided in the Discord server, and is not changed here."""
    user = await _account(db, user_id)
    refuse_to_touch(user.discord_id, admin)

    _ADMIN_USER_ALLOWED_FIELDS = {
        "battle_tag", "email", "is_available", "email_order_updates", "wow_roles", "specialties",
    }  # advertiser_tier excluded: use /admin/tiers/override/{user_id} for audited tier changes
    update_data = data.model_dump(exclude_unset=True)

    # Handle roles update: accept `roles` array (preferred) or legacy `role` string
    from app.models.user import compute_primary_role, build_roles_from_single
    old_roles = roles_of(user)
    new_roles = update_data.get("roles") or (build_roles_from_single(update_data["role"]) if "role" in update_data else old_roles)
    if ("admin" in new_roles) != has_role(user, "admin"):
        raise HTTPException(400, "The admin role is given and taken away in the Discord server. The website follows it")
    if "specialties" in update_data and not {"booster", "admin"} & set(new_roles):
        raise HTTPException(400, "They are not a booster. Give them the Booster role first")

    before = user.said_specialties
    for field, value in update_data.items():
        if field in _ADMIN_USER_ALLOWED_FIELDS:
            setattr(user, field, value)
    # None before: nobody had asked them, and now nobody does
    if "specialties" in update_data and (before is None or set(user.specialties) != set(before)):
        await log_user_event(db, AuditAction.BOOSTER_SPECIALTIES_CHANGED, user, admin, details={
            "before": None if before is None else [*map(category_name, before)], "after": [*map(category_name, user.specialties)],
        })
    changes_roles = set(new_roles) != set(old_roles)
    if changes_roles:
        user.roles = new_roles
        user.role = compute_primary_role(user.roles)

    await db.commit()
    await db.refresh(user)
    manager.give_roles(user.discord_id, roles_of(user))

    updated = UpdatedUser.model_validate(user)
    if "advertiser" in old_roles and "advertiser" not in new_roles:
        updated.has_gold = await what_they_have(db, user)
    if changes_roles and has_bot():
        await db.commit()  # it only read: the bot can take seconds, and needs no connection
        # Here it is saved, and the server decides: the admin reads if they have to do it there by hand.
        answer = await tell_bot("role-change", {
            "discord_id": user.discord_id, "old_roles": old_roles, "new_roles": new_roles,
        })
        updated.roles_in_discord = bool(answer and answer.get("success"))
    return updated


class UpdatePermissionsRequest(BaseModel):
    permissions: list[str] = Field(max_length=len(ALL_PERMISSIONS))  # all that they have from now on: none of them, too


@router.patch("/users/{user_id}/permissions")
async def update_admin_permissions(
    user_id: UUID,
    data: UpdatePermissionsRequest,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Update an admin user's granular permissions. Only the owner can do this."""
    if not is_owner(admin.discord_id):
        raise HTTPException(status_code=403, detail="Only the owner of the website can change the permissions of an admin")

    user = await _account(db, user_id)
    if not has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="User is not an admin")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot modify your own permissions")

    # Validate all permissions are known
    for p in data.permissions:
        if p not in ALL_PERMISSIONS:
            raise HTTPException(status_code=400, detail=f"Unknown permission: {p}")

    old_permissions = list(user.admin_permissions or [])
    user.admin_permissions = data.permissions
    await db.commit()

    # Audit log: permission changes are security-sensitive and must be tracked
    from app.services.audit_service import log_audit_event
    from app.models.audit import AuditAction
    await log_audit_event(
        db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="admin_permissions",
        resource_id=str(user.id),
        resource_name=user.discord_username,
        details={
            "old_permissions": old_permissions,
            "new_permissions": data.permissions,
            "target_user": str(user.id),
        },
    )
    await db.commit()

    return {"message": "Permissions updated", "permissions": data.permissions}


@router.post("/users/{user_id}/sign-out")
async def sign_somebody_out(
    user_id: UUID,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """End every session of somebody, who can sign in again. Only the owner does it, also to another admin, who cannot be banned."""
    if not is_owner(admin.discord_id):
        raise HTTPException(status_code=403, detail="Only the owner of the website can sign somebody out everywhere")
    user = await _account(db, user_id)
    await sign_out_everywhere(db, user, by=admin)
    return {"message": f"{user.discord_username} is signed out everywhere"}


@router.get("/boosters", response_model=list[BoosterToChoose])
async def list_boosters(
    available_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """List all boosters and admins (who can also be assigned to orders), with what it takes to choose one."""
    query = select(User).where(
        or_(
            User.roles.contains(["booster"]),
            User.roles.contains(["admin"]),
        )
    )
    if available_only:
        query = query.where(User.is_available == True)

    query = query.order_by(func.lower(User.discord_username), User.id)
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    boosters = result.scalars().all()

    return [BoosterToChoose.model_validate(b) for b in boosters]


@router.post("/users/{user_id}/ban")
async def ban_user(
    user_id: UUID,
    ban: bool = True,
    reason: str | None = Query(None, max_length=500),
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Ban or unban a user. Also bans/unbans from Discord server."""
    if str(user_id) == str(admin.id):
        raise HTTPException(status_code=400, detail="Cannot ban yourself")

    user = await _account(db, user_id)
    refuse_to_touch(user.discord_id, admin)

    if has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="Cannot ban an admin")

    user.is_banned = ban
    user.ban_reason = reason if ban else None
    await log_user_event(
        db, AuditAction.USER_BANNED if ban else AuditAction.USER_UNBANNED, user, admin, details={"reason": reason},
    )
    await db.commit()
    if ban:
        try:
            await end_sessions(user.discord_id, 4003)
        except Exception:  # they are suspended already: no request of theirs is answered
            logger.error("Could not end the sessions of somebody who was suspended", exc_info=True)

    # Here it is saved, whatever Discord does: the admin reads if they have to do it there by hand.
    in_discord = await tell_bot("user-ban", {
        "discord_id": user.discord_id,
        "ban": ban,
        "reason": reason or f"{'Banned' if ban else 'Unbanned'} via web admin panel",
    }) is not None
    return {
        "message": _done_in_both(user.discord_username, "banned" if ban else "unbanned", in_discord), "discord": in_discord,
        "has_gold": await what_they_have(db, user) if ban else None,  # of the customers, and what they owe
    }


def _done_in_both(name: str, what: str, in_discord: bool) -> str:
    return f"{name} has been {what}, here and in Discord" if in_discord else f"{name} has been {what} here. Discord did not do it"


class Deletion(BaseModel):
    """What an admin reads before they delete an account."""
    open: list[str]  # why it cannot be yet
    orders: dict[str, UUID]  # the ones that `open` names, by their number: what the web opens with each
    has_history: bool  # its orders, or anything else that stays without them
    balance: int  # what they have left to pay their orders, which goes with the account
    owes: int  # as an affiliate, which nobody asks for after that


async def _owes(db: AsyncSession, user: User) -> int:
    return await db.scalar(select(Affiliate.owes).where(Affiliate.user_id == user.id)) or 0


def _refuse_to_delete(user: User | None, admin: User) -> User:
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    refuse_to_touch(user.discord_id, admin)
    if has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="Cannot delete an admin")
    return user


@router.get("/users/{user_id}/deletion", response_model=Deletion)
async def before_deleting(
    user_id: UUID,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """For the question of the web. It changes nothing."""
    user = _refuse_to_delete(await _account(db, user_id), admin)
    still_open = await what_is_open(db, user)
    named = select(Order.order_number, Order.id).where(Order.order_number.in_(re.findall(r"[\w-]+", " ".join(still_open))))
    return Deletion(
        open=still_open, orders=dict((await db.execute(named)).tuples().all()), has_history=await has_history(db, user),
        balance=sum(await balances_of(db, user)), owes=await _owes(db, user),
    )


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: UUID,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Delete the data of a user (admin only), for good. Their orders and what adds up stay, without them. Not an admin, nor somebody with
    something open. Also kicks from Discord."""
    user = _refuse_to_delete(await lock_account(db, user_id), admin)
    if still_open := await what_is_open(db, user):
        raise HTTPException(409, f"This account cannot be deleted yet. {'. '.join(still_open)}.")

    name, discord_id, balance, kept = user.discord_username, user.discord_id, sum(await balances_of(db, user)), await has_history(db, user)
    owed, applications = await _owes(db, user), await applications_shown(db, user)
    files = await delete_account(db, user)
    await log_audit_event(
        db, AuditAction.USER_DELETED, admin, resource_type="user", resource_id=str(user_id), resource_name=DELETED_USER,
        details={"history_kept": kept, **({"balance_lost": balance} if balance else {}), **({"debt_forgotten": owed} if owed else {})},
    )
    await hold_back_the_sync(discord_id)
    await db.commit()
    await forget_copies(user_id, discord_id, files)

    in_discord = await tell_bot("user-kick", {"discord_id": discord_id, "reason": "User deleted via web admin panel"}) is not None
    # Nobody to write to: it only deletes the message with what they wrote, whose buttons would find nothing
    left = [message for webhook, message in applications if await tell_bot(webhook, {
        "discord_id": None, "approved": False, "admin_notes": None, "discord_message_id": message,
    }) is None]
    by_hand = ". Their application is still in its channel of Discord: delete that message by hand" if left else ""
    return {"message": f"{_done_in_both(name, 'removed', in_discord)}{by_hand}", "discord": in_discord}
